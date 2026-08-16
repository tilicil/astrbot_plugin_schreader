"""电控 IGBT 温度采样模块。

支持 DPWM 13-bit ADC 帧解码、NTC 查表温度换算、滑动平均滤波及过温保护判定。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum, auto
from typing import Deque, Iterable, Sequence


class FrameType(Enum):
    ADC = auto()
    DIAG0 = auto()
    DIAG1 = auto()


class TempFault(Enum):
    NONE = auto()
    SENSOR_OPEN = auto()
    SENSOR_SHORT = auto()
    OVER_TEMP_WARN = auto()
    OVER_TEMP_FAULT = auto()
    OTP_ACTIVE = auto()
    INVALID_FRAME = auto()


@dataclass(frozen=True)
class TempSampleResult:
    temperature_c: float | None
    adc_raw: int | None
    frame_type: FrameType
    duty_percent: float
    fault: TempFault
    filtered: bool = False


@dataclass(frozen=True)
class DpwmDecodeResult:
    frame_type: FrameType
    adc_raw: int | None
    duty_percent: float
    otp_active: bool = False


# 默认 NTC 查表: (ADC 原始值, 温度 °C)，按 ADC 升序排列
DEFAULT_NTC_LUT: tuple[tuple[int, float], ...] = (
    (50, 150.0),
    (200, 125.0),
    (500, 100.0),
    (1000, 85.0),
    (1500, 75.0),
    (2000, 65.0),
    (2500, 55.0),
    (3000, 45.0),
    (3500, 25.0),
    (3800, 0.0),
    (3950, -25.0),
    (4090, -40.0),
)

DPWM_ADC_FRAME_MAX_DUTY = 50.0
DPWM_DIAG0_MIN_DUTY = 50.0
DPWM_DIAG1_MIN_DUTY = 75.0
DPWM_RAW_BITS = 13
DPWM_RAW_MAX = (1 << DPWM_RAW_BITS) - 1

# DIAG0 固定位: BIT12=1, BIT1=1, BIT0=0
DIAG0_FIXED_BITS = (1 << 12) | (1 << 1)
DIAG1_FIXED_BITS = (1 << 12) | (1 << 11) | (1 << 1)
DIAG_OTP_BIT = 2
# 56.6% 近似值不足以置位 BIT2(OTP)；精确占空比见 DPWM 诊断表
DIAG0_OTP_TEST_DUTY = 56.6162109375  # DIAG0: BIT9+BIT4+BIT3+BIT2
DIAG0_OTP_ONLY_DUTY = 50.0732421875   # DIAG0: 仅 BIT2(OTP) 可变位


def classify_dpwm_frame(duty_percent: float) -> FrameType:
    if duty_percent < DPWM_ADC_FRAME_MAX_DUTY:
        return FrameType.ADC
    if duty_percent >= DPWM_DIAG1_MIN_DUTY:
        return FrameType.DIAG1
    return FrameType.DIAG0


def duty_to_dpwm_raw(duty_percent: float) -> int:
    clamped = max(0.0, min(100.0, duty_percent))
    return round(clamped / 100.0 * DPWM_RAW_MAX)


def decode_dpwm_adc_raw(duty_percent: float) -> int:
    """从 ADC 帧占空比解码 12-bit 有效采样值 (BIT11..BIT0)。"""
    if classify_dpwm_frame(duty_percent) is not FrameType.ADC:
        raise ValueError(f"占空比 {duty_percent}% 不属于 ADC 帧 (< {DPWM_ADC_FRAME_MAX_DUTY}%)")
    raw = duty_to_dpwm_raw(duty_percent)
    return raw & 0x0FFF


def _greedy_decode_diag_variable_bits(remaining_duty: float, start_bit: int, end_bit: int) -> int:
    value = 0
    for bit in range(start_bit, end_bit - 1, -1):
        weight = 100.0 / (2 ** (DPWM_RAW_BITS - bit))
        if remaining_duty >= weight - 1e-9:
            value |= 1 << bit
            remaining_duty -= weight
    return value


def decode_dpwm_diag_raw(duty_percent: float) -> tuple[int, FrameType]:
    frame_type = classify_dpwm_frame(duty_percent)
    if frame_type is FrameType.ADC:
        raise ValueError("诊断帧解码需要占空比 >= 50%")

    fixed_bits = DIAG1_FIXED_BITS if frame_type is FrameType.DIAG1 else DIAG0_FIXED_BITS
    fixed_duty = sum(100.0 / (2 ** (DPWM_RAW_BITS - bit)) for bit in range(DPWM_RAW_BITS) if (fixed_bits >> bit) & 1)
    remaining = duty_percent - fixed_duty
    variable = _greedy_decode_diag_variable_bits(remaining, 10, DIAG_OTP_BIT)
    return fixed_bits | variable, frame_type


def decode_dpwm_frame(duty_percent: float) -> DpwmDecodeResult:
    frame_type = classify_dpwm_frame(duty_percent)
    if frame_type is FrameType.ADC:
        return DpwmDecodeResult(
            frame_type=frame_type,
            adc_raw=decode_dpwm_adc_raw(duty_percent),
            duty_percent=duty_percent,
        )

    diag_raw, frame_type = decode_dpwm_diag_raw(duty_percent)
    otp_active = frame_type is FrameType.DIAG0 and bool(diag_raw & (1 << DIAG_OTP_BIT))
    return DpwmDecodeResult(
        frame_type=frame_type,
        adc_raw=None,
        duty_percent=duty_percent,
        otp_active=otp_active,
    )


def interpolate_ntc_temperature(adc_raw: int, lut: Sequence[tuple[int, float]] = DEFAULT_NTC_LUT) -> float:
    if adc_raw <= lut[0][0]:
        return lut[0][1]
    if adc_raw >= lut[-1][0]:
        return lut[-1][1]

    for (adc_lo, temp_lo), (adc_hi, temp_hi) in zip(lut, lut[1:]):
        if adc_lo <= adc_raw <= adc_hi:
            if adc_hi == adc_lo:
                return temp_lo
            ratio = (adc_raw - adc_lo) / (adc_hi - adc_lo)
            return temp_lo + ratio * (temp_hi - temp_lo)

    return lut[-1][1]


def detect_sensor_fault(
    adc_raw: int,
    open_threshold: int = 30,
    short_threshold: int = 4080,
) -> TempFault:
    if adc_raw <= open_threshold:
        return TempFault.SENSOR_OPEN
    if adc_raw >= short_threshold:
        return TempFault.SENSOR_SHORT
    return TempFault.NONE


def classify_temperature_fault(
    temperature_c: float,
    warn_threshold: float = 100.0,
    fault_threshold: float = 125.0,
) -> TempFault:
    if temperature_c >= fault_threshold:
        return TempFault.OVER_TEMP_FAULT
    if temperature_c >= warn_threshold:
        return TempFault.OVER_TEMP_WARN
    return TempFault.NONE


class IgbtTempSampler:
    """IGBT 温度采样器：DPWM 解码 + NTC 换算 + 可选滑动平均。"""

    def __init__(
        self,
        *,
        lut: Sequence[tuple[int, float]] = DEFAULT_NTC_LUT,
        filter_window: int = 1,
        warn_threshold_c: float = 100.0,
        fault_threshold_c: float = 125.0,
        open_threshold: int = 30,
        short_threshold: int = 4080,
    ) -> None:
        if filter_window < 1:
            raise ValueError("filter_window 必须 >= 1")
        self._lut = tuple(lut)
        self._filter_window = filter_window
        self._warn_threshold_c = warn_threshold_c
        self._fault_threshold_c = fault_threshold_c
        self._open_threshold = open_threshold
        self._short_threshold = short_threshold
        self._history: Deque[float] = deque(maxlen=filter_window)

    @property
    def filter_window(self) -> int:
        return self._filter_window

    def reset_filter(self) -> None:
        self._history.clear()

    def _apply_filter(self, temperature_c: float) -> float:
        self._history.append(temperature_c)
        return sum(self._history) / len(self._history)

    def sample_from_adc(self, adc_raw: int, *, apply_filter: bool = True) -> TempSampleResult:
        sensor_fault = detect_sensor_fault(adc_raw, self._open_threshold, self._short_threshold)
        if sensor_fault is not TempFault.NONE:
            return TempSampleResult(
                temperature_c=None,
                adc_raw=adc_raw,
                frame_type=FrameType.ADC,
                duty_percent=-1.0,
                fault=sensor_fault,
            )

        temperature = interpolate_ntc_temperature(adc_raw, self._lut)
        filtered = False
        if apply_filter and self._filter_window > 1:
            temperature = self._apply_filter(temperature)
            filtered = True

        temp_fault = classify_temperature_fault(
            temperature, self._warn_threshold_c, self._fault_threshold_c
        )
        return TempSampleResult(
            temperature_c=temperature,
            adc_raw=adc_raw,
            frame_type=FrameType.ADC,
            duty_percent=-1.0,
            fault=temp_fault,
            filtered=filtered,
        )

    def sample_from_duty(self, duty_percent: float, *, apply_filter: bool = True) -> TempSampleResult:
        decoded = decode_dpwm_frame(duty_percent)

        if decoded.frame_type is not FrameType.ADC:
            fault = TempFault.OTP_ACTIVE if decoded.otp_active else TempFault.INVALID_FRAME
            return TempSampleResult(
                temperature_c=None,
                adc_raw=None,
                frame_type=decoded.frame_type,
                duty_percent=duty_percent,
                fault=fault,
            )

        result = self.sample_from_adc(decoded.adc_raw, apply_filter=apply_filter)
        return TempSampleResult(
            temperature_c=result.temperature_c,
            adc_raw=result.adc_raw,
            frame_type=FrameType.ADC,
            duty_percent=duty_percent,
            fault=result.fault,
            filtered=result.filtered,
        )

    def sample_batch(
        self,
        duty_samples: Iterable[float],
        *,
        apply_filter: bool = True,
    ) -> list[TempSampleResult]:
        return [self.sample_from_duty(duty, apply_filter=apply_filter) for duty in duty_samples]
