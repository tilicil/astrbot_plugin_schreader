#!/usr/bin/env python3
"""Generate DPWM 13-bit diagnostic frame Excel workbook."""

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

OUTPUT = "/workspace/DPWM_诊断表.xlsx"

# Bit definitions: (bit_index, duty_power, adc_desc, diag0_desc, diag1_desc)
BITS = [
    (12, 1, "0", "1 (Frame Indicator)", "1 (Frame Indicator)"),
    (11, 2, "ADC [11]", "0 (DIAG0 Select)", "1 (DIAG1 Select)"),
    (10, 3, "ADC [10]", "Secondary ASC Enable", "Secondary ASC Enable"),
    (9, 4, "ADC [9]", "Bipolar Supply Used", "BIST OK"),
    (8, 5, "ADC [8]", "UVLO3 Fault", "DESAT Fault"),
    (7, 6, "ADC [7]", "OVLO3 Fault", "GM Fault"),
    (6, 7, "ADC [6]", "UVLO2 Fault", "OSM Fault"),
    (5, 8, "ADC [5]", "OVLO2 Fault", "STP Fault"),
    (4, 9, "ADC [4]", "No Life Sign", "Deadtime Warning"),
    (3, 10, "ADC [3]", "OVLO1 Fault", "PWM Integrity Fault"),
    (2, 11, "ADC [2]", "OTP (Over Temp Prot)", "Gate State"),
    (1, 12, "ADC [1]", "1 (Fixed)", "1 (Fixed)"),
    (0, 13, "ADC [0]", "0 (Fixed)", "0 (Fixed)"),
]

DIAG0_FAULTS = {
    10: "Secondary ASC Enable",
    9: "Bipolar Supply Used",
    8: "UVLO3 Fault",
    7: "OVLO3 Fault",
    6: "UVLO2 Fault",
    5: "OVLO2 Fault",
    4: "No Life Sign",
    3: "OVLO1 Fault",
    2: "OTP (Over Temp Prot)",
}

DIAG1_FAULTS = {
    10: "Secondary ASC Enable",
    9: "BIST OK",
    8: "DESAT Fault",
    7: "GM Fault",
    6: "OSM Fault",
    5: "STP Fault",
    4: "Deadtime Warning",
    3: "PWM Integrity Fault",
    2: "Gate State",
}


def style_header(ws, row, cols, fill_color="4472C4"):
    fill = PatternFill("solid", fgColor=fill_color)
    font = Font(bold=True, color="FFFFFF")
    thin = Side(style="thin")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for c in range(1, cols + 1):
        cell = ws.cell(row=row, column=c)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border


def main():
    wb = Workbook()

    # ===== Sheet 1: 参考表 =====
    ws = wb.active
    ws.title = "DPWM帧格式表"

    headers = ["BITx", "ADC Frame Data", "DIAG0 Frame Data", "DIAG1 Frame Data", "Duty", "Duty (%)"]
    for col, h in enumerate(headers, 1):
        ws.cell(row=1, column=col, value=h)
    style_header(ws, 1, len(headers))

    for i, (bit, power, adc, d0, d1) in enumerate(BITS, start=2):
        ws.cell(row=i, column=1, value=f"BIT{bit}")
        ws.cell(row=i, column=2, value=adc)
        ws.cell(row=i, column=3, value=d0)
        ws.cell(row=i, column=4, value=d1)
        ws.cell(row=i, column=5, value=f"=1/2^{power}")
        ws.cell(row=i, column=6, value=f"=E{i}*100")
        ws.cell(row=i, column=6).number_format = "0.00"

    ws.column_dimensions["A"].width = 8
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 22
    ws.column_dimensions["D"].width = 22
    ws.column_dimensions["E"].width = 10
    ws.column_dimensions["F"].width = 10

    # ===== Sheet 2: 占空比解码 =====
    ws2 = wb.create_sheet("占空比解码")

    ws2["A1"] = "输入占空比 (%)"
    ws2["B1"] = 56.6
    ws2["B1"].number_format = "0.0"
    ws2["A1"].font = Font(bold=True)

    ws2["A2"] = "原始值 (13-bit)"
    ws2["B2"] = "=ROUND(B1/100*2^13,0)"
    ws2["A3"] = "校验占空比 (%)"
    ws2["B3"] = "=B2/2^13*100"
    ws2["B3"].number_format = "0.0000"

    ws2["A5"] = "帧类型"
    ws2["B5"] = (
        '=IF(BITAND(BITRSHIFT($B$2,12),1)=0,"ADC帧",'
        'IF(BITAND(BITRSHIFT($B$2,11),1)=0,"DIAG0诊断帧","DIAG1诊断帧"))'
    )

    ws2["A6"] = "帧类型有效性"
    ws2["B6"] = (
        '=IF(B5="ADC帧","有效",'
        'IF(AND(BITAND(BITRSHIFT($B$2,1),1)=1,BITAND($B$2,1)=0),"有效","无效(固定位不符)"))'
    )

    # Bit decode table
    hdr_row = 8
    bit_headers = ["BITx", "位值", "权重(%)", "DIAG0含义", "DIAG1含义", "故障状态"]
    for col, h in enumerate(bit_headers, 1):
        ws2.cell(row=hdr_row, column=col, value=h)
    style_header(ws2, hdr_row, len(bit_headers), fill_color="548235")

    for idx, (bit, power, adc, d0, d1) in enumerate(BITS):
        r = hdr_row + 1 + idx
        ws2.cell(row=r, column=1, value=f"BIT{bit}")
        # 位值提取公式
        ws2.cell(row=r, column=2, value=f"=BITAND(BITRSHIFT($B$2,{bit}),1)")
        ws2.cell(row=r, column=3, value=f"=C{r}*100/2^{power}" if False else f"=B{r}*100/2^{power}")
        ws2.cell(row=r, column=3).number_format = "0.00000"
        ws2.cell(row=r, column=4, value=d0)
        ws2.cell(row=r, column=5, value=d1)
        # 故障状态: 仅当该位=1且为可诊断位时显示
        ws2.cell(
            row=r,
            column=6,
            value=(
                f'=IF(B{r}=0,"—",'
                f'IF($B$5="DIAG0诊断帧",D{r},'
                f'IF($B$5="DIAG1诊断帧",E{r},"ADC数据")))'
            ),
        )

    fault_row = hdr_row + len(BITS) + 3
    ws2.cell(row=fault_row, column=1, value="故障汇总 (DIAG帧)").font = Font(bold=True, size=12)
    ws2.merge_cells(start_row=fault_row, start_column=1, end_row=fault_row, end_column=6)

    # 汇总公式: 收集所有激活的故障位
    first_data = hdr_row + 1
    last_data = hdr_row + len(BITS)
    ws2.cell(
        row=fault_row + 1,
        column=1,
        value=(
            f'=IF($B$5="ADC帧","非诊断帧, BIT12=0 为ADC采样数据",'
            f'IF($B$6="无效(固定位不符)","警告: 测量值与DIAG固定位(BIT1=1,BIT0=0)不符, 结果仅供参考",'
            f'TEXTJOIN("、",TRUE,'
            f'IF(B{first_data}:B{last_data}=1,'
            f'IF($B$5="DIAG0诊断帧",D{first_data}:D{last_data},E{first_data}:E{last_data}),""))))'
        ),
    )
    ws2.merge_cells(
        start_row=fault_row + 1, start_column=1, end_row=fault_row + 1, end_column=6
    )
    ws2.cell(row=fault_row + 1, column=1).alignment = Alignment(wrap_text=True)

    # 56.6% 分析说明
    note_row = fault_row + 3
    ws2.cell(row=note_row, column=1, value="56.6% 分析说明:").font = Font(bold=True)
    notes = [
        "56.6% = 50% + 6.25% + 0.20% + 0.10% + 0.05% (BIT12+BIT9+BIT4+BIT3+BIT2)",
        "BIT12=1 → 诊断帧; BIT11=0 → DIAG0",
        "若按测量精度匹配最近有效DIAG0帧(含固定位BIT1=1): 56.62%",
        "→ Bipolar Supply Used + No Life Sign + OVLO1 Fault + OTP",
    ]
    for i, note in enumerate(notes):
        ws2.cell(row=note_row + 1 + i, column=1, value=note)
        ws2.merge_cells(
            start_row=note_row + 1 + i, start_column=1,
            end_row=note_row + 1 + i, end_column=6,
        )

    ws2.column_dimensions["A"].width = 18
    ws2.column_dimensions["B"].width = 10
    ws2.column_dimensions["C"].width = 12
    ws2.column_dimensions["D"].width = 24
    ws2.column_dimensions["E"].width = 24
    ws2.column_dimensions["F"].width = 24

    # ===== Sheet 3: 公式说明 =====
    ws3 = wb.create_sheet("公式说明")
    formulas = [
        ("核心公式", ""),
        ("原始值", "=ROUND(占空比%/100 * 2^13, 0)"),
        ("提取BITn", "=BITAND(BITRSHIFT(原始值, n), 1)"),
        ("BITn权重(%)", "=位值 * 100 / 2^(13-n)  即 BIT12用2^1, BIT0用2^13"),
        ("校验占空比", "=原始值 / 2^13 * 100"),
        ("帧类型判断", "=IF(BIT12=0,\"ADC\", IF(BIT11=0,\"DIAG0\",\"DIAG1\"))"),
        ("故障汇总", "=TEXTJOIN(\"、\",TRUE, IF(位值=1, 对应诊断含义, \"\"))"),
        ("", ""),
        ("兼容Excel 2013及以下(无BIT函数)", ""),
        ("提取BITn", "=MOD(INT(原始值/2^n), 2)"),
        ("", ""),
        ("56.6% 精确分解", "50%+6.25%+0.20%+0.10%+0.05% = BIT12+BIT9+BIT4+BIT3+BIT2"),
        ("DIAG0故障", "Bipolar Supply Used, No Life Sign, OVLO1 Fault, OTP"),
    ]
    ws3["A1"] = "项目"
    ws3["B1"] = "公式/说明"
    style_header(ws3, 1, 2, fill_color="7030A0")
    for i, (a, b) in enumerate(formulas, 2):
        ws3.cell(row=i, column=1, value=a)
        ws3.cell(row=i, column=2, value=b)
    ws3.column_dimensions["A"].width = 30
    ws3.column_dimensions["B"].width = 60

    wb.save(OUTPUT)
    print(f"Saved: {OUTPUT}")


if __name__ == "__main__":
    main()
