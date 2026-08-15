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
    ws2["B1"] = 76.17
    ws2["B1"].number_format = "0.00"
    ws2["A1"].font = Font(bold=True)

    ws2["A2"] = "原始值 (13-bit, 仅供参考)"
    ws2["B2"] = "=ROUND(B1/100*2^13,0)"

    ws2["A5"] = "帧类型"
    ws2["B5"] = (
        '=IF(B1<50,"ADC帧",'
        'IF(B1>=75,"DIAG1诊断帧","DIAG0诊断帧"))'
    )

    # 固定位贡献 (DIAG帧: BIT12=1, BIT1=1固定, BIT0=0固定)
    ws2["A3"] = "固定位占空比 (%)"
    ws2["B3"] = (
        '=IF(B5="ADC帧",0,'
        '50+100/2^12+IF(B5="DIAG1诊断帧",25,0))'
    )
    ws2["B3"].number_format = "0.00000"
    ws2["A4"] = "可变位剩余占空比 (%)"
    ws2["B4"] = "=B1-B3"
    ws2["B4"].number_format = "0.00000"

    # Bit decode table
    hdr_row = 8
    bit_headers = ["BITx", "位值", "权重(%)", "DIAG0含义", "DIAG1含义", "故障状态", "可变位剩余(%)"]
    for col, h in enumerate(bit_headers, 1):
        ws2.cell(row=hdr_row, column=col, value=h)
    style_header(ws2, hdr_row, len(bit_headers), fill_color="548235")

    # BIT10 行起做可变位贪心解码 (G列逐级递减剩余占空比)
    bit10_row = hdr_row + 1 + 2
    ws2.cell(row=bit10_row, column=7, value="=$B$4")

    for idx, (bit, power, adc, d0, d1) in enumerate(BITS):
        r = hdr_row + 1 + idx
        ws2.cell(row=r, column=1, value=f"BIT{bit}")
        w_formula = f"100/2^{power}"
        if bit == 1:
            bit_formula = '=IF($B$5="ADC帧",BITAND(BITRSHIFT($B$2,1),1),1)'
        elif bit == 0:
            bit_formula = '=IF($B$5="ADC帧",BITAND($B$2,1),0)'
        elif bit == 12:
            bit_formula = '=IF($B$5="ADC帧",BITAND(BITRSHIFT($B$2,12),1),1)'
        elif bit == 11:
            bit_formula = (
                '=IF($B$5="ADC帧",BITAND(BITRSHIFT($B$2,11),1),'
                'IF($B$5="DIAG1诊断帧",1,0))'
            )
        elif 2 <= bit <= 10:
            if bit < 10:
                prev_power = 13 - (bit + 1)
                ws2.cell(row=r, column=7, value=f"=G{r-1}-B{r-1}*100/2^{prev_power}")
            bit_formula = (
                f'=IF($B$5="ADC帧",BITAND(BITRSHIFT($B$2,{bit}),1),'
                f'IF(G{r}>={w_formula},1,0))'
            )
        else:
            bit_formula = f'=BITAND(BITRSHIFT($B$2,{bit}),1)'
        ws2.cell(row=r, column=2, value=bit_formula)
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
            f'=IF($B$5="ADC帧","非诊断帧, 占空比<50% 为ADC采样数据",'
            f'TEXTJOIN("、",TRUE,'
            f'IF(B{first_data}:B{last_data}=1,'
            f'IF($B$5="DIAG0诊断帧",D{first_data}:D{last_data},E{first_data}:E{last_data}),"")))'
        ),
    )
    ws2.merge_cells(
        start_row=fault_row + 1, start_column=1, end_row=fault_row + 1, end_column=6
    )
    ws2.cell(row=fault_row + 1, column=1).alignment = Alignment(wrap_text=True)

    # 解码说明
    note_row = fault_row + 3
    ws2.cell(row=note_row, column=1, value="解码规则:").font = Font(bold=True)
    notes = [
        "DIAG帧固定位: BIT12=1, BIT1=1(0.02441%), BIT0=0 — 必须先计入再分解可变位",
        "DIAG0固定位合计=50.02441%; DIAG1固定位合计=75.02441%",
        "76.17%: 固定位75.02441% + 可变位1.14559% → DIAG1",
        "→ OSM Fault + Deadtime Warning + PWM Integrity Fault + Gate State",
        "56.6%: 固定位50.02441% + 可变位6.57559% → DIAG0",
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
        ("帧类型判断", "=IF(占空比<50,\"ADC\", IF(占空比>=75,\"DIAG1\",\"DIAG0\"))"),
        ("固定位占空比", "=50 + 100/2^12 + IF(DIAG1,25,0)"),
        ("可变位剩余", "=占空比 - 固定位占空比"),
        ("可变位解码", "从BIT10到BIT2贪心: IF(剩余>=该位权重, 1, 0), 并递减剩余"),
        ("DIAG固定位", "BIT12=1, BIT1=1(固定), BIT0=0(固定) — 必须先扣除"),
        ("故障汇总", "=TEXTJOIN(\"、\",TRUE, IF(位值=1, 对应诊断含义, \"\"))"),
        ("", ""),
        ("76.17% DIAG1", "固定位75.02441% + 可变1.14559%"),
        ("76.17% 故障", "OSM Fault, Deadtime Warning, PWM Integrity Fault, Gate State"),
        ("56.6% DIAG0", "固定位50.02441% + 可变6.57559%"),
        ("56.6% 故障", "Bipolar Supply Used, No Life Sign, OVLO1 Fault, OTP"),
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
