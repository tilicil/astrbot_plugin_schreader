"""IGBT 温度采样模块单元测试。"""

import math

import pytest

from src.igbt_temp_sampling import (
    DEFAULT_NTC_LUT,
    DIAG0_OTP_ONLY_DUTY,
    DIAG0_OTP_TEST_DUTY,
    DPWM_ADC_FRAME_MAX_DUTY,
    FrameType,
    IgbtTempSampler,
    TempFault,
    classify_dpwm_frame,
    decode_dpwm_adc_raw,
    decode_dpwm_frame,
    detect_sensor_fault,
    duty_to_dpwm_raw,
    interpolate_ntc_temperature,
)


class TestDpwmFrameClassification:
    @pytest.mark.parametrize(
        "duty,expected",
        [
            (0.0, FrameType.ADC),
            (24.99, FrameType.ADC),
            (49.99, FrameType.ADC),
            (50.0, FrameType.DIAG0),
            (56.6, FrameType.DIAG0),
            (74.99, FrameType.DIAG0),
            (75.0, FrameType.DIAG1),
            (76.17, FrameType.DIAG1),
            (99.99, FrameType.DIAG1),
        ],
    )
    def test_classify_dpwm_frame(self, duty: float, expected: FrameType) -> None:
        assert classify_dpwm_frame(duty) is expected


class TestDpwmAdcDecode:
    def test_duty_to_raw_boundary(self) -> None:
        assert duty_to_dpwm_raw(0.0) == 0
        assert duty_to_dpwm_raw(100.0) == 8191

    def test_adc_frame_extracts_lower_12_bits(self) -> None:
        # 25% 占空比 → raw=2048, ADC[11:0]=2048
        assert decode_dpwm_adc_raw(25.0) == 2048

    def test_adc_frame_known_point(self) -> None:
        # 12.5% → raw=1024
        assert decode_dpwm_adc_raw(12.5) == 1024

    def test_reject_non_adc_frame(self) -> None:
        with pytest.raises(ValueError, match="不属于 ADC 帧"):
            decode_dpwm_adc_raw(50.0)

    def test_adc_frame_upper_boundary(self) -> None:
        duty = DPWM_ADC_FRAME_MAX_DUTY - 0.01
        raw = decode_dpwm_adc_raw(duty)
        assert 0 <= raw <= 0x0FFF


class TestDpwmDiagDecode:
    def test_diag0_otp_active(self) -> None:
        result = decode_dpwm_frame(DIAG0_OTP_TEST_DUTY)
        assert result.frame_type is FrameType.DIAG0
        assert result.otp_active is True
        assert result.adc_raw is None

    def test_diag0_otp_only_duty(self) -> None:
        result = decode_dpwm_frame(DIAG0_OTP_ONLY_DUTY)
        assert result.frame_type is FrameType.DIAG0
        assert result.otp_active is True

    def test_diag1_no_otp(self) -> None:
        result = decode_dpwm_frame(76.17)
        assert result.frame_type is FrameType.DIAG1
        assert result.otp_active is False

    def test_adc_frame_no_otp(self) -> None:
        result = decode_dpwm_frame(25.0)
        assert result.frame_type is FrameType.ADC
        assert result.adc_raw == 2048
        assert result.otp_active is False


class TestNtcInterpolation:
    def test_lut_boundary_low(self) -> None:
        assert interpolate_ntc_temperature(0) == DEFAULT_NTC_LUT[0][1]

    def test_lut_boundary_high(self) -> None:
        assert interpolate_ntc_temperature(5000) == DEFAULT_NTC_LUT[-1][1]

    def test_lut_exact_point(self) -> None:
        for adc, temp in DEFAULT_NTC_LUT:
            assert math.isclose(interpolate_ntc_temperature(adc), temp)

    def test_lut_linear_interpolation_midpoint(self) -> None:
        # ADC 350 介于 (200,125) 与 (500,100) 之间，取中点
        temp = interpolate_ntc_temperature(350)
        assert math.isclose(temp, 112.5)

    def test_lut_monotonic_decreasing_with_adc(self) -> None:
        temps = [interpolate_ntc_temperature(adc) for adc in range(0, 4100, 100)]
        assert all(temps[i] >= temps[i + 1] for i in range(len(temps) - 1))


class TestSensorFaultDetection:
    @pytest.mark.parametrize(
        "adc,expected",
        [
            (0, TempFault.SENSOR_OPEN),
            (30, TempFault.SENSOR_OPEN),
            (31, TempFault.NONE),
            (4080, TempFault.SENSOR_SHORT),
            (4095, TempFault.SENSOR_SHORT),
            (2000, TempFault.NONE),
        ],
    )
    def test_detect_sensor_fault(self, adc: int, expected: TempFault) -> None:
        assert detect_sensor_fault(adc) is expected


class TestIgbtTempSampler:
    def setup_method(self) -> None:
        self.sampler = IgbtTempSampler(filter_window=1)

    def test_sample_from_adc_normal(self) -> None:
        result = self.sampler.sample_from_adc(2000)
        assert result.fault is TempFault.NONE
        assert result.temperature_c is not None
        assert math.isclose(result.temperature_c, 65.0)
        assert result.adc_raw == 2000

    def test_sample_from_adc_open_circuit(self) -> None:
        result = self.sampler.sample_from_adc(10)
        assert result.fault is TempFault.SENSOR_OPEN
        assert result.temperature_c is None

    def test_sample_from_adc_short_circuit(self) -> None:
        result = self.sampler.sample_from_adc(4090)
        assert result.fault is TempFault.SENSOR_SHORT
        assert result.temperature_c is None

    def test_over_temp_warning(self) -> None:
        sampler = IgbtTempSampler(warn_threshold_c=80.0, fault_threshold_c=120.0)
        result = sampler.sample_from_adc(1000)  # 85°C
        assert result.fault is TempFault.OVER_TEMP_WARN

    def test_over_temp_fault(self) -> None:
        sampler = IgbtTempSampler(warn_threshold_c=80.0, fault_threshold_c=90.0)
        result = sampler.sample_from_adc(1000)  # 85°C
        assert result.fault is TempFault.OVER_TEMP_WARN
        result = sampler.sample_from_adc(500)  # 100°C
        assert result.fault is TempFault.OVER_TEMP_FAULT

    def test_sample_from_duty_adc_frame(self) -> None:
        result = self.sampler.sample_from_duty(25.0)
        assert result.frame_type is FrameType.ADC
        assert result.adc_raw == 2048
        assert result.fault is TempFault.NONE
        assert result.temperature_c is not None

    def test_sample_from_duty_diag0_otp(self) -> None:
        result = self.sampler.sample_from_duty(DIAG0_OTP_TEST_DUTY)
        assert result.frame_type is FrameType.DIAG0
        assert result.fault is TempFault.OTP_ACTIVE
        assert result.temperature_c is None

    def test_sample_from_duty_diag1_invalid(self) -> None:
        result = self.sampler.sample_from_duty(76.17)
        assert result.frame_type is FrameType.DIAG1
        assert result.fault is TempFault.INVALID_FRAME

    def test_moving_average_filter(self) -> None:
        sampler = IgbtTempSampler(filter_window=3)
        r1 = sampler.sample_from_adc(2000, apply_filter=True)  # 65°C
        r2 = sampler.sample_from_adc(2000, apply_filter=True)
        r3 = sampler.sample_from_adc(2000, apply_filter=True)
        assert r3.filtered is True
        assert math.isclose(r3.temperature_c, 65.0)

        sampler.reset_filter()
        sampler.sample_from_adc(2000, apply_filter=True)
        sampler.sample_from_adc(2000, apply_filter=True)
        r4 = sampler.sample_from_adc(1000, apply_filter=True)  # 85°C
        expected = (65.0 + 65.0 + 85.0) / 3
        assert math.isclose(r4.temperature_c, expected)

    def test_filter_window_invalid(self) -> None:
        with pytest.raises(ValueError, match="filter_window"):
            IgbtTempSampler(filter_window=0)

    def test_sample_batch(self) -> None:
        duties = [25.0, 25.0, DIAG0_OTP_TEST_DUTY]
        results = self.sampler.sample_batch(duties)
        assert len(results) == 3
        assert results[0].frame_type is FrameType.ADC
        assert results[2].fault is TempFault.OTP_ACTIVE
