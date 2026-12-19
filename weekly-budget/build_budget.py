"""Builds Weekly-Paycheck-Budget.xlsx — a reusable, formula-driven weekly budget dashboard.

Run:  python build_budget.py [output_path]
"""
import sys
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side, Protection
from openpyxl.formatting.rule import FormulaRule, DataBarRule, CellIsRule
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.chart import DoughnutChart, BarChart, Reference
from openpyxl.chart.series import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText
from openpyxl.chart.layout import Layout, ManualLayout
from openpyxl.drawing.line import LineProperties
from openpyxl.drawing.text import Paragraph, ParagraphProperties, CharacterProperties, Font as DFont
from openpyxl.utils import get_column_letter, column_index_from_string

GOOGLE = "--google" in sys.argv
_args = [a for a in sys.argv[1:] if not a.startswith("--")]
OUT = _args[0] if _args else ("Weekly-Paycheck-Budget-Google.xlsx" if GOOGLE else "Weekly-Paycheck-Budget.xlsx")

# ── Palette ────────────────────────────────────────────────────────────────
BG = "191B35"        # page background
HDR = "343754"       # slate lavender section headers / column headers
ROW_A = "1F2140"     # table row (navy)
ROW_B = "262843"     # table row (charcoal)
INPUT = "30335A"     # editable field
GRID = "3A3D60"      # thin borders
MINT = "C8E99A"      # income
CORAL = "F39A91"     # expenses
YELLOW = "F6DF85"    # savings
PURPLE = "C99AEF"    # debt
WHITE = "FFFFFF"
LIGHT = "D9DAE8"     # soft light gray text
MUTED = "8F92B3"     # captions
CORAL_TINT = "3A2944"  # unpaid / overspent row tint
MINT_TINT = "2A3A35"   # completed row tint
FONT = "Arial"

CUR = '$#,##0.00;-$#,##0.00;"–"'
CUR_DASH = '$#,##0.00;-$#,##0.00;$0.00'
DATE = 'm/d/yy;;'
DATE_LONG = 'mmm d, yyyy;;'
PCT = '0%;-0%;"–"'

CHECK, BOX = "☑", "☐"
# Excel version: ☐/☑ dropdown.  Google version: real checkboxes (TRUE/FALSE), created by the Apps Script.
PAID = "TRUE" if GOOGLE else f'"{CHECK}"'
PAID_DEFAULT = False if GOOGLE else BOX
WB_NAME = "Weekly Budget"
WBQ = "'Weekly Budget'!"
HQ = "'Weekly History'!"


def fill(c):
    return PatternFill("solid", start_color=c, end_color=c)


def font(color=LIGHT, size=10, bold=False, italic=False):
    return Font(name=FONT, size=size, bold=bold, italic=italic, color=color)


thin = Side(style="thin", color=GRID)
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)
NOBORDER = Border()

wb = Workbook()
ws = wb.active
ws.title = WB_NAME

input_ranges = []  # cells to unlock on protected sheets


def cols(a, b):
    return [get_column_letter(i) for i in range(column_index_from_string(a), column_index_from_string(b) + 1)]


def paint_background(sheet, last_col, last_row):
    for r in range(1, last_row + 1):
        for c in range(1, column_index_from_string(last_col) + 1):
            cell = sheet.cell(r, c)
            cell.fill = fill(BG)
            cell.font = font()


def box(sheet, rng, *, bg=None, f=None, align=None, border=None, fmt=None, merge=False, value=None):
    """Style every cell of a range; optionally merge and set the anchor value."""
    if merge and ":" in rng:
        sheet.merge_cells(rng)
    first = rng.split(":")[0]
    if value is not None:
        sheet[first] = value
    for row in sheet[rng] if ":" in rng else [[sheet[rng]]]:
        for cell in row:
            if bg:
                cell.fill = fill(bg)
            if f:
                cell.font = f
            if align:
                cell.alignment = align
            if border is not None:
                cell.border = border
            if fmt:
                cell.number_format = fmt


LEFT = Alignment(horizontal="left", vertical="center", indent=1)
RIGHT = Alignment(horizontal="right", vertical="center", indent=1)
CENTER = Alignment(horizontal="center", vertical="center")
WRAP = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)


def section(sheet, row, c1, c2, title, accent, text_color=BG):
    rng = f"{c1}{row}:{c2}{row}"
    box(sheet, rng, bg=accent, f=font(text_color, 10, bold=True), align=LEFT, merge=True, value=title)
    sheet.row_dimensions[row].height = 22


def headers(sheet, row, spec):
    """spec: list of (range, text, align)"""
    for rng, text, al in spec:
        al = Alignment(horizontal=al.horizontal, vertical="center", wrap_text=True, indent=al.indent)
        box(sheet, rng, bg=HDR, f=font(LIGHT, 7, bold=True), align=al, border=BORDER,
            merge=":" in rng, value=text.upper())
    sheet.row_dimensions[row].height = 22


def cell_style(sheet, rng, *, row_idx, is_input=False, fmt=None, align=LEFT, color=None, bold=False, value=None):
    bg = INPUT if is_input else (ROW_A if row_idx % 2 == 0 else ROW_B)
    col = color or (WHITE if is_input else LIGHT)
    box(sheet, rng, bg=bg, f=font(col, 10, bold=bold), align=align, border=BORDER, fmt=fmt,
        merge=":" in rng, value=value)
    if is_input:
        input_ranges.append((sheet, rng))


def total_style(sheet, rng, *, fmt=None, align=RIGHT, color=WHITE, value=None):
    top = Side(style="thin", color="6E7199")
    box(sheet, rng, bg=HDR, f=font(color, 10, bold=True), align=align,
        border=Border(left=thin, right=thin, top=top, bottom=thin), fmt=fmt, merge=":" in rng, value=value)


# ── Weekly Budget sheet geometry ─────────────────────────────────────────────
LAST_ROW = 112
paint_background(ws, "S", LAST_ROW)
ws.sheet_view.showGridLines = False
ws.sheet_view.zoomScale = 90
widths = {"A": 2, "B": 26, "I": 3, "J": 26, "S": 2}
for c in cols("C", "H") + cols("K", "R"):
    widths[c] = 14
for c, w in widths.items():
    ws.column_dimensions[c].width = w
for r in range(1, LAST_ROW + 1):
    ws.row_dimensions[r].height = 22
ws.row_dimensions[1].height = 10
ws.row_dimensions[4].height = 10

# ── Title + legend ───────────────────────────────────────────────────────────
ws["B2"] = "Weekly Paycheck Budget"
ws["B2"].font = font(WHITE, 20, bold=True)
ws.row_dimensions[2].height = 32
ws["B3"] = "Type only in the lighter fields. Everything else calculates automatically."
ws["B3"].font = font(MUTED, 9, italic=True)
box(ws, "N2", bg=INPUT, f=font(WHITE, 8, bold=True), align=CENTER, border=BORDER, value="INPUT")
box(ws, "O2:P2", f=font(LIGHT, 9), align=LEFT, merge=True, value="Editable — type here")
box(ws, "N3", bg=ROW_A, f=font(LIGHT, 8, bold=True), align=CENTER, border=BORDER, value="AUTO")
box(ws, "O3:P3", f=font(LIGHT, 9), align=LEFT, merge=True, value="Formula — leave as is")
box(ws, "Q2:R2", f=font(LIGHT, 9), align=RIGHT, merge=True, value="Tick the box when paid" if GOOGLE else f"{CHECK} = paid   {BOX} = not yet")
box(ws, "Q3:R3", f=font(MUTED, 9), align=RIGHT, merge=True, value="Budget menu ▸ Start new week" if GOOGLE else "See ‘How To Use’ tab")

# Row anchors
INC1, INC2, INC_T = 19, 24, 25
BILL1, BILL2, BILL_T = 19, 29, 30
CAT1, CAT2, CAT_T = 29, 39, 40
SAV1, SAV2, SAV_T = 34, 40, 41
DEBT1, DEBT2, DEBT_T = 45, 49, 50
TX1, TX2, TX_T = 68, 107, 108
H1, H2 = 10, 113  # history log rows

# ── 1. Dashboard (B5:H15) ────────────────────────────────────────────────────
section(ws, 5, "B", "H", "WEEKLY PAYCHECK DASHBOARD", HDR, WHITE)
lab = font(MUTED, 8, bold=True)
for rng, text in [("B6", "WEEK BEGINNING"), ("C6:D6", "WEEK ENDING"), ("E6:F6", "PAYCHECK DATE"), ("G6:H6", "BUDGET STATUS")]:
    box(ws, rng, f=lab, align=LEFT, merge=":" in rng, value=text)
for rng in ["B7", "C7:D7", "E7:F7"]:
    box(ws, rng, bg=INPUT, f=font(WHITE, 11, bold=True), align=LEFT, border=BORDER, fmt=DATE_LONG, merge=":" in rng)
    input_ranges.append((ws, rng))
ws.row_dimensions[7].height = 24

# KPI tiles
LEFT_TO_SPEND = (f"=D{INC_T}-(M{BILL_T}+SUMIFS(L{BILL1}:L{BILL2},M{BILL1}:M{BILL2},\"\"))-M{SAV_T}"
                 f"-(O{DEBT_T}+SUMIFS(N{DEBT1}:N{DEBT2},O{DEBT1}:O{DEBT2},\"\"))-K11-D{CAT_T}")
box(ws, "B9", bg=ROW_A, f=font(LIGHT, 9, bold=True), align=CENTER, value="LEFT TO SPEND THIS WEEK",
    border=Border(top=Side(style="medium", color=MINT)))
box(ws, "B10:B13", bg=ROW_A, f=font(MINT, 30, bold=True), align=CENTER, fmt='$#,##0.00;-$#,##0.00;$0.00',
    merge=True, value=LEFT_TO_SPEND)
box(ws, "B14:B15", bg=ROW_A, f=font(MUTED, 8, italic=True), merge=True,
    align=Alignment(horizontal="center", vertical="center", wrap_text=True),
    value="Income received minus bills, savings, debt, emergency money & spending so far")

tiles = [
    ("C", "D", "INCOME", MINT, [("Paycheck received", f"=D{INC1}"),
                                 ("Additional income", f"=SUM(D{INC1+1}:D{INC2})"),
                                 ("Total available money", f"=D{INC_T}")]),
    ("E", "F", "SPENDING", CORAL, [("Total planned expenses", f"=L{BILL_T}+C{CAT_T}"),
                                   ("Total actual expenses", f"=M{BILL_T}+D{CAT_T}"),
                                   ("Remaining money", f"=D{INC_T}-M{BILL_T}-D{CAT_T}-M{SAV_T}-O{DEBT_T}")]),
    ("G", "H", "ALLOCATED", YELLOW, [("Allocated to savings", f"=M{SAV_T}"),
                                     ("Allocated toward debt", f"=N{DEBT_T}"),
                                     ("Unallocated money", f"=D{INC_T}-K14")]),
]
value_colors = {"Allocated toward debt": PURPLE, "Unallocated money": WHITE}
for c1, c2, title, accent, items in tiles:
    box(ws, f"{c1}9:{c2}9", bg=ROW_A, f=font(accent, 8, bold=True), align=LEFT, merge=True, value=title,
        border=Border(top=Side(style="medium", color=accent)))
    for i, (label, formula) in enumerate(items):
        r = 10 + i * 2
        box(ws, f"{c1}{r}:{c2}{r}", bg=ROW_A, f=font(MUTED, 8), align=LEFT, merge=True, value=label)
        box(ws, f"{c1}{r+1}:{c2}{r+1}", bg=ROW_A, f=font(value_colors.get(label, accent), 14, bold=True),
            align=LEFT, merge=True, fmt=CUR_DASH, value=formula)

box(ws, "G7:H7", bg=ROW_A, f=font(MINT, 11, bold=True), align=LEFT, border=BORDER, merge=True)

# ── 7. Allocation (J5:R15) ───────────────────────────────────────────────────
section(ws, 5, "J", "R", "WEEKLY BUDGET ALLOCATION  ·  WHERE EVERY DOLLAR GOES", HDR, WHITE)
headers(ws, 6, [("J6", "Category", LEFT), ("K6", "Amount", RIGHT), ("L6", "% of paycheck", RIGHT)])
alloc = [
    ("Bills", f"=L{BILL_T}", False),
    ("Everyday expenses", f"=C{CAT_T}", False),
    ("Savings", f"=M{SAV_T}", False),
    ("Debt payments", f"=N{DEBT_T}", False),
    ("Emergency money", None, True),
    ("Personal spending", None, True),
    ("Remaining / unallocated", f"=MAX(0,D{INC_T}-SUM(K7:K12))", False),
]
alloc_colors = [CORAL, "F7C3BC", YELLOW, PURPLE, "8E92C9", "E3C7F7", MINT]
for i, (name, formula, is_in) in enumerate(alloc):
    r = 7 + i
    cell_style(ws, f"J{r}", row_idx=i, value=name, color=alloc_colors[i], bold=True)
    cell_style(ws, f"K{r}", row_idx=i, is_input=is_in, fmt=CUR, align=RIGHT, value=formula)
    cell_style(ws, f"L{r}", row_idx=i, fmt=PCT, align=RIGHT, value=f"=IF($D${INC_T}>0,K{r}/$D${INC_T},0)")
total_style(ws, "J14", align=LEFT, value="Total planned")
total_style(ws, "K14", fmt=CUR, value="=SUM(K7:K12)")
total_style(ws, "L14", fmt=PCT, value=f"=IF($D${INC_T}>0,K14/$D${INC_T},0)")
box(ws, "J15:L15", bg=ROW_A, f=font(MINT, 9, bold=True), align=WRAP, border=BORDER, merge=True,
    value=(f'=IF(D{INC_T}=0,"Enter income to see your allocation",IF(K14>D{INC_T},'
           f'"▲ Over-allocated by "&TEXT(K14-D{INC_T},"$#,##0.00"),'
           f'"● Within paycheck · "&TEXT(K13,"$#,##0.00")&" unallocated"))'))
ws.row_dimensions[15].height = 30
box(ws, "M6:R15", bg=ROW_A)

# ── 2. Income (B17:H25) ──────────────────────────────────────────────────────
section(ws, 17, "B", "H", "PAYCHECK & INCOME TRACKER", MINT)
headers(ws, 18, [("B18", "Income source", LEFT), ("C18", "Expected", RIGHT), ("D18", "Actual received", RIGHT),
                 ("E18", "Date received", CENTER), ("F18", "Difference", RIGHT)])
for i, name in enumerate(["Main paycheck", "Second job", "Overtime", "Side hustle", "Bonuses", "Other income"]):
    r = INC1 + i
    cell_style(ws, f"B{r}", row_idx=i, is_input=True, value=name)
    cell_style(ws, f"C{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"D{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"E{r}", row_idx=i, is_input=True, fmt=DATE, align=CENTER)
    cell_style(ws, f"F{r}", row_idx=i, fmt=CUR, align=RIGHT, value=f'=IF(AND(C{r}="",D{r}=""),"",N(D{r})-N(C{r}))')
total_style(ws, f"B{INC_T}", align=LEFT, value="Total income")
total_style(ws, f"C{INC_T}", fmt=CUR, value=f"=SUM(C{INC1}:C{INC2})")
total_style(ws, f"D{INC_T}", fmt=CUR, value=f"=SUM(D{INC1}:D{INC2})", color=MINT)
total_style(ws, f"E{INC_T}")
total_style(ws, f"F{INC_T}", fmt=CUR, value=f"=D{INC_T}-C{INC_T}")


def side_tiles(sheet, c1, c2, top, title, accent, items):
    box(sheet, f"{c1}{top}:{c2}{top}", bg=HDR, f=font(accent, 8, bold=True), align=LEFT, merge=True, value=title)
    r = top + 1
    for label, formula, fmt in items:
        box(sheet, f"{c1}{r}:{c2}{r}", bg=ROW_A, f=font(MUTED, 8), align=LEFT, merge=True, value=label)
        box(sheet, f"{c1}{r+1}:{c2}{r+1}", bg=ROW_A, f=font(WHITE, 12, bold=True), align=LEFT, merge=True,
            fmt=fmt, value=formula)
        r += 2


side_tiles(ws, "G", "H", 18, "INCOME CHECK", MINT, [
    ("Expected this week", f"=C{INC_T}", CUR_DASH),
    ("Received so far", f"=D{INC_T}", CUR_DASH),
    ("% of expected received", f"=IF(C{INC_T}>0,D{INC_T}/C{INC_T},0)", "0%"),
])
box(ws, f"G24:H{INC_T}", bg=ROW_A)

# ── 3. Bills (J17:R30) ───────────────────────────────────────────────────────
section(ws, 17, "J", "R", "WEEKLY BILL PAYMENT TRACKER", CORAL)
headers(ws, 18, [("J18", "Bill", LEFT), ("K18", "Due date", CENTER), ("L18", "Budgeted", RIGHT),
                 ("M18", "Actual", RIGHT), ("N18", "Paid", CENTER), ("O18", "Payment date", CENTER),
                 ("P18", "Remaining", RIGHT)])
bills = ["Rent / mortgage", "Electricity", "Water", "Gas", "Internet", "Phone", "Insurance", "Car payment",
         "Subscriptions", "Childcare", "Other bills"]
for i, name in enumerate(bills):
    r = BILL1 + i
    cell_style(ws, f"J{r}", row_idx=i, is_input=True, value=name)
    cell_style(ws, f"K{r}", row_idx=i, is_input=True, fmt=DATE, align=CENTER)
    cell_style(ws, f"L{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"M{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"N{r}", row_idx=i, is_input=True, align=CENTER, value=PAID_DEFAULT)
    ws[f"N{r}"].font = font(MUTED, 13)
    cell_style(ws, f"O{r}", row_idx=i, is_input=True, fmt=DATE, align=CENTER)
    cell_style(ws, f"P{r}", row_idx=i, fmt=CUR, align=RIGHT,
               value=f'=IF(N{r}={PAID},0,MAX(0,N(L{r})-N(M{r})))')
total_style(ws, f"J{BILL_T}", align=LEFT, value="Total bills")
total_style(ws, f"K{BILL_T}")
total_style(ws, f"L{BILL_T}", fmt=CUR, value=f"=SUM(L{BILL1}:L{BILL2})")
total_style(ws, f"M{BILL_T}", fmt=CUR, value=f"=SUM(M{BILL1}:M{BILL2})", color=CORAL)
total_style(ws, f"N{BILL_T}", align=CENTER, value=f'=COUNTIF(N{BILL1}:N{BILL2},{PAID})&" paid"')
total_style(ws, f"O{BILL_T}")
total_style(ws, f"P{BILL_T}", fmt=CUR, value=f"=SUM(P{BILL1}:P{BILL2})")
BILLS_PAID = (f'SUMIFS(M{BILL1}:M{BILL2},N{BILL1}:N{BILL2},{PAID})'
              f'+SUMIFS(L{BILL1}:L{BILL2},N{BILL1}:N{BILL2},{PAID},M{BILL1}:M{BILL2},"")')
UNPAID_COUNT = (f'SUMPRODUCT((N{BILL1}:N{BILL2}<>{PAID})*'
                f'((N(+L{BILL1}:L{BILL2})>0)+(N(+M{BILL1}:M{BILL2})>0)>0))')
side_tiles(ws, "Q", "R", 18, "BILL STATUS", CORAL, [
    ("Total bills due", f"=L{BILL_T}", CUR_DASH),
    ("Total bills paid", f"={BILLS_PAID}", CUR_DASH),
    ("Remaining bills", f"=P{BILL_T}", CUR_DASH),
    ("Unpaid bills", f'=SUMPRODUCT((N{BILL1}:N{BILL2}<>{PAID})*(((L{BILL1}:L{BILL2}<>"")+(M{BILL1}:M{BILL2}<>""))>0))', "0"),
    ("Overdue (past due date)", f'=SUMPRODUCT((N{BILL1}:N{BILL2}<>{PAID})*(K{BILL1}:K{BILL2}<>"")*(K{BILL1}:K{BILL2}<TODAY()))', "0"),
])
box(ws, f"Q29:R{BILL_T}", bg=ROW_A)

# ── 4a. Spending by category (B27:H40) ───────────────────────────────────────
section(ws, 27, "B", "H", "WEEKLY SPENDING BY CATEGORY", CORAL)
headers(ws, 28, [("B28", "Category", LEFT), ("C28", "Weekly budget", RIGHT), ("D28", "Spent", RIGHT),
                 ("E28", "Left in budget", RIGHT), ("F28", "% used", RIGHT), ("G28", "Purchases", CENTER),
                 ("H28", "Status", LEFT)])
categories = ["Groceries", "Restaurants / eating out", "Gas / transportation", "Household supplies",
              "Personal care", "Shopping", "Entertainment", "Medical", "Pets", "Kids / family", "Miscellaneous"]
TX_CAT, TX_ACT = f"$E${TX1}:$E${TX2}", f"$H${TX1}:$H${TX2}"
for i, name in enumerate(categories):
    r = CAT1 + i
    cell_style(ws, f"B{r}", row_idx=i, is_input=True, value=name)
    cell_style(ws, f"C{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"D{r}", row_idx=i, fmt=CUR, align=RIGHT, value=f"=SUMIF({TX_CAT},B{r},{TX_ACT})")
    cell_style(ws, f"E{r}", row_idx=i, fmt=CUR, align=RIGHT, value=f"=N(C{r})-D{r}")
    cell_style(ws, f"F{r}", row_idx=i, fmt=PCT, align=RIGHT, value=f'=IF(N(C{r})>0,D{r}/C{r},IF(D{r}>0,1,0))')
    cell_style(ws, f"G{r}", row_idx=i, fmt='0;-0;"–"', align=CENTER, value=f"=COUNTIF({TX_CAT},B{r})")
    cell_style(ws, f"H{r}", row_idx=i, color=MINT, bold=True,
               value=f'=IF(AND(N(C{r})=0,D{r}=0),"",IF(D{r}>N(C{r}),"▲ Over","● On track"))')
total_style(ws, f"B{CAT_T}", align=LEFT, value="Total everyday spending")
total_style(ws, f"C{CAT_T}", fmt=CUR, value=f"=SUM(C{CAT1}:C{CAT2})")
total_style(ws, f"D{CAT_T}", fmt=CUR, value=f"=SUM(D{CAT1}:D{CAT2})", color=CORAL)
total_style(ws, f"E{CAT_T}", fmt=CUR, value=f"=C{CAT_T}-D{CAT_T}")
total_style(ws, f"F{CAT_T}", fmt=PCT, value=f"=IF(C{CAT_T}>0,D{CAT_T}/C{CAT_T},0)")
total_style(ws, f"G{CAT_T}", fmt='0', align=CENTER, value=f"=SUM(G{CAT1}:G{CAT2})")
total_style(ws, f"H{CAT_T}", align=LEFT,
            value=f'=IF(D{CAT_T}>C{CAT_T},"▲ Over","● On track")')

# ── 5. Savings (J32:R41) ─────────────────────────────────────────────────────
section(ws, 32, "J", "R", "SAVINGS TRACKER", YELLOW)
headers(ws, 33, [("J33", "Savings goal", LEFT), ("K33", "Target", RIGHT), ("L33", "Starting balance", RIGHT),
                 ("M33", "Weekly contribution", RIGHT), ("N33", "Current balance", RIGHT),
                 ("O33", "Remaining", RIGHT), ("P33", "% completed", RIGHT), ("Q33:R33", "Progress", LEFT)])
goals = ["Emergency fund", "General savings", "Vacation", "Holiday savings", "Car maintenance", "Home savings",
         "Other savings goal"]
SAV_HIST_COLS = cols("Q", "W")
DEBT_HIST_COLS = cols("X", "AB")
HIST_KEY = f"{HQ}$B${H1}:$B${H2}"
for i, name in enumerate(goals):
    r = SAV1 + i
    hc = SAV_HIST_COLS[i]
    prior = f'SUMIFS({HQ}${hc}${H1}:${hc}${H2},{HIST_KEY},"<>"&$B$7)'
    cell_style(ws, f"J{r}", row_idx=i, is_input=True, value=name)
    cell_style(ws, f"K{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"L{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"M{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"N{r}", row_idx=i, fmt=CUR, align=RIGHT, color=YELLOW, bold=True,
               value=f"=N(L{r})+{prior}+N(M{r})")
    cell_style(ws, f"O{r}", row_idx=i, fmt=CUR, align=RIGHT, value=f"=MAX(0,N(K{r})-N{r})")
    cell_style(ws, f"P{r}", row_idx=i, fmt=PCT, align=RIGHT, value=f"=IF(N(K{r})>0,MIN(1,N{r}/K{r}),0)")
    cell_style(ws, f"Q{r}:R{r}", row_idx=i, color=YELLOW,
               value=(f'=IF(N(K{r})=0,"",REPT("█",ROUND(P{r}*12,0))&REPT("░",12-ROUND(P{r}*12,0))'
                      f'&IF(P{r}>=1,"  Done!",""))'))
total_style(ws, f"J{SAV_T}", align=LEFT, value="Total savings")
for c in "KLMNO":
    total_style(ws, f"{c}{SAV_T}", fmt=CUR, value=f"=SUM({c}{SAV1}:{c}{SAV2})",
                color=YELLOW if c in "MN" else WHITE)
total_style(ws, f"P{SAV_T}", fmt=PCT, value=f"=IF(K{SAV_T}>0,MIN(1,N{SAV_T}/K{SAV_T}),0)")
total_style(ws, f"Q{SAV_T}:R{SAV_T}", align=LEFT, color=MUTED,
            value=f'=COUNTIFS(P{SAV1}:P{SAV2},">=1",K{SAV1}:K{SAV2},">0")&" of "&COUNTIF(K{SAV1}:K{SAV2},">0")&" goals reached"')

# ── 6. Debt (J43:R50) ────────────────────────────────────────────────────────
section(ws, 43, "J", "R", "DEBT PAYMENT TRACKER", PURPLE)
headers(ws, 44, [("J44", "Debt", LEFT), ("K44", "Starting balance", RIGHT), ("L44", "Current balance", RIGHT),
                 ("M44", "Minimum payment", RIGHT), ("N44", "Planned payment", RIGHT),
                 ("O44", "Actual payment", RIGHT), ("P44", "Remaining balance", RIGHT),
                 ("Q44", "Due date", CENTER), ("R44", "Paid", CENTER)])
debts = ["Credit cards", "Personal loans", "Car loans", "Student loans", "Other debts"]
for i, name in enumerate(debts):
    r = DEBT1 + i
    hc = DEBT_HIST_COLS[i]
    prior = f'SUMIFS({HQ}${hc}${H1}:${hc}${H2},{HIST_KEY},"<>"&$B$7)'
    cell_style(ws, f"J{r}", row_idx=i, is_input=True, value=name)
    cell_style(ws, f"K{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"L{r}", row_idx=i, fmt=CUR, align=RIGHT, value=f"=MAX(0,N(K{r})-{prior})")
    cell_style(ws, f"M{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"N{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"O{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"P{r}", row_idx=i, fmt=CUR, align=RIGHT, color=PURPLE, bold=True,
               value=f"=MAX(0,L{r}-N(O{r}))")
    cell_style(ws, f"Q{r}", row_idx=i, is_input=True, fmt=DATE, align=CENTER)
    cell_style(ws, f"R{r}", row_idx=i, is_input=True, align=CENTER, value=PAID_DEFAULT)
    ws[f"R{r}"].font = font(MUTED, 13)
total_style(ws, f"J{DEBT_T}", align=LEFT, value="Total debt")
for c in "KLMNOP":
    total_style(ws, f"{c}{DEBT_T}", fmt=CUR, value=f"=SUM({c}{DEBT1}:{c}{DEBT2})",
                color=PURPLE if c in "OP" else WHITE)
total_style(ws, f"Q{DEBT_T}")
total_style(ws, f"R{DEBT_T}", align=CENTER, value=f'=COUNTIF(R{DEBT1}:R{DEBT2},{PAID})&" paid"')
# debt mini-summary line
box(ws, f"J{DEBT_T+1}:R{DEBT_T+1}", f=font(MUTED, 9, italic=True), align=LEFT, merge=True,
    value=(f'="Total debt "&TEXT(L{DEBT_T},"$#,##0.00")&"   ·   Payments made this week "&TEXT(O{DEBT_T},"$#,##0.00")'
           f'&"   ·   Outstanding after payments "&TEXT(P{DEBT_T},"$#,##0.00")'))

# ── 8. Weekly financial summary (B42:H52) ────────────────────────────────────
section(ws, 42, "B", "H", "WEEKLY FINANCIAL SUMMARY", HDR, WHITE)
headers(ws, 43, [("B43", "", LEFT), ("C43:D43", "Planned", RIGHT), ("E43:F43", "Actual", RIGHT),
                 ("G43:H43", "Status", LEFT)])
PLANNED_OUT = f"L{BILL_T}+C{CAT_T}+M{SAV_T}+N{DEBT_T}"
summary = [
    ("Total income", f"=C{INC_T}", f"=D{INC_T}",
     f'=IF(AND(C{INC_T}=0,D{INC_T}=0),"",IF(D{INC_T}>=C{INC_T},"● On target","▼ Below expected"))'),
    ("Total bills", f"=L{BILL_T}", f"=M{BILL_T}",
     f'=IF(M{BILL_T}>L{BILL_T},"▲ Over budget",IF(P{BILL_T}>0,"○ "&TEXT(P{BILL_T},"$#,##0")&" still due","● Within budget"))'),
    ("Total expenses", f"=C{CAT_T}", f"=D{CAT_T}",
     f'=IF(D{CAT_T}>C{CAT_T},"▲ Over budget","● Within budget")'),
    ("Total savings contributions", f"=M{SAV_T}", f"=M{SAV_T}",
     f'=IF(M{SAV_T}>0,"● Saving this week","○ Nothing saved yet")'),
    ("Total debt payments", f"=N{DEBT_T}", f"=O{DEBT_T}",
     f'=IF(N{DEBT_T}=0,"",IF(O{DEBT_T}>=N{DEBT_T},"● Paid as planned","▼ Below plan"))'),
    ("Total money remaining", f"=D{INC_T}-({PLANNED_OUT})", "=F15",
     '=IF(E49<0,"▲ Spent more than received","● Positive balance")'),
    ("Budget vs actual spending", f"=L{BILL_T}+C{CAT_T}", f"=M{BILL_T}+D{CAT_T}",
     '=IF(E50>C50,"▲ Over budget","● Within budget")'),
    ("Amount over / under budget", "", "=C50-E50",
     '=IF(AND(C50=0,E50=0),"",IF(E51>=0,"● Under budget","▲ Over budget"))'),
]
for i, (label, plan, actual, status) in enumerate(summary):
    r = 44 + i
    cell_style(ws, f"B{r}", row_idx=i, value=label, color=WHITE)
    cell_style(ws, f"C{r}:D{r}", row_idx=i, fmt=CUR, align=RIGHT, value=plan)
    fmt = '"Under by "$#,##0.00;"Over by "$#,##0.00;$0.00' if i == 7 else CUR
    cell_style(ws, f"E{r}:F{r}", row_idx=i, fmt=fmt, align=RIGHT, value=actual, color=WHITE, bold=True)
    cell_style(ws, f"G{r}:H{r}", row_idx=i, value=status, color=MINT, bold=True)
box(ws, "B52:H52", bg=ROW_A, f=font(MINT, 11, bold=True), align=CENTER, border=BORDER, merge=True,
    value=('=IF(AND(C50=0,E50=0),"Add your budget to see how your week is going",'
           'IF(E51>=0,"●  You are within budget this week — nice work","▲  You are over budget — check the categories marked Over"))'))
ws.row_dimensions[52].height = 28
# Dashboard status now knows the summary row (E51 = over/under)
ws["G7"] = f'=IF(D{INC_T}=0,"Enter your paycheck",IF(OR(B10<0,E51<0),"▲ Over budget","● On track"))'
# "Remaining money" in summary refers to dashboard tile E15 (merged E15:F15)
ws["E49"] = "=E15"

# ── Quick steps (B54:H64) ────────────────────────────────────────────────────
section(ws, 54, "B", "H", "EVERY PAYDAY · 4 QUICK STEPS", HDR, WHITE)
steps = [
    ("1", "Save last week: on the ‘Weekly History’ tab, copy the highlighted THIS WEEK row and paste it as Values into the next empty log row."),
    ("2", "Clear last week: click the Name Box (left of the formula bar), type ClearWeek, press Enter, then press Delete. Formulas and formatting stay."),
    ("3", "Enter the new week dates and your paycheck (Main paycheck → Actual received)."),
    ("4", f"Pay bills and mark them {CHECK}, log each purchase in the Expense Tracker below, and watch Left To Spend."),
    ("★", "Savings and debt balances carry forward automatically from your Weekly History — no retyping."),
]
if GOOGLE:
    steps = [
        ("1", "Top menu ▸ Budget ▸ Start new week. It saves this week to Weekly History, clears last week’s entries and moves the dates forward 7 days."),
        ("2", "Check the new dates, then enter your paycheck (Main paycheck → Actual received)."),
        ("3", "Tick each bill’s Paid box as you pay it, and log every purchase in the Expense Tracker below."),
        ("4", "Watch Left To Spend. Budget ▸ Save this week to History can be used any time — it updates the week, never duplicates it."),
        ("★", "Savings and debt balances carry forward automatically from your Weekly History — no retyping."),
    ]
for i, (n, text) in enumerate(steps):
    r = 55 + i * 2
    box(ws, f"B{r}:B{r+1}", bg=ROW_A, f=font(YELLOW if n == "★" else MINT, 14, bold=True), align=CENTER, merge=True, value=n)
    box(ws, f"C{r}:H{r+1}", bg=ROW_A, f=font(LIGHT, 9), merge=True,
        align=Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1), value=text)
box(ws, "B64:H64", bg=BG)

# chart frame (bar chart sits over J53:R64)
section(ws, 53, "J", "R", "BUDGET VS ACTUAL BY CATEGORY", CORAL)
box(ws, "J54:R64", bg=ROW_A)

# ── 4b. Transaction tracker (B66:R108) ───────────────────────────────────────
section(ws, 66, "B", "R", "WEEKLY EXPENSE TRACKER  ·  LOG EVERY PURCHASE", CORAL)
headers(ws, 67, [("B67", "Date", CENTER), ("C67:D67", "Description", LEFT), ("E67:F67", "Category", LEFT),
                 ("G67", "Budgeted", RIGHT), ("H67", "Actual", RIGHT), ("I67:J67", "Difference", RIGHT),
                 ("K67:R67", "Notes", LEFT)])
for i in range(TX2 - TX1 + 1):
    r = TX1 + i
    cell_style(ws, f"B{r}", row_idx=i, is_input=True, fmt=DATE, align=CENTER)
    cell_style(ws, f"C{r}:D{r}", row_idx=i, is_input=True)
    cell_style(ws, f"E{r}:F{r}", row_idx=i, is_input=True)
    cell_style(ws, f"G{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"H{r}", row_idx=i, is_input=True, fmt=CUR, align=RIGHT)
    cell_style(ws, f"I{r}:J{r}", row_idx=i, fmt=CUR, align=RIGHT,
               value=f'=IF(OR(G{r}="",H{r}=""),"",G{r}-H{r})')
    cell_style(ws, f"K{r}:R{r}", row_idx=i, is_input=True)
total_style(ws, f"B{TX_T}:F{TX_T}", align=LEFT, value=f'="Total weekly spending  ·  "&COUNT(H{TX1}:H{TX2})&" purchases"')
total_style(ws, f"G{TX_T}", fmt=CUR, value=f"=SUM(G{TX1}:G{TX2})")
total_style(ws, f"H{TX_T}", fmt=CUR, value=f"=SUM(H{TX1}:H{TX2})", color=CORAL)
total_style(ws, f"I{TX_T}:J{TX_T}", fmt=CUR, value=f'=SUMPRODUCT(--(G{TX1}:G{TX2}<>""),--(H{TX1}:H{TX2}<>""),G{TX1}:G{TX2}-H{TX1}:H{TX2})')
total_style(ws, f"K{TX_T}:R{TX_T}", align=LEFT, color=MUTED,
            value=(f'=IF(SUMPRODUCT((H{TX1}:H{TX2}<>"")*(E{TX1}:E{TX2}=""))>0,'
                   f'"▲ Some purchases have no category — they are not counted in category totals","")'))
box(ws, f"B{TX_T+1}:R{TX_T+1}", f=font(MUTED, 8, italic=True), merge=True, align=LEFT,
    value="Need more rows? Review ▸ Unprotect Sheet (no password), then insert rows inside the table above the Total row.")

# ── Data validation ──────────────────────────────────────────────────────────
dv_cat = DataValidation(type="list", formula1=f"=$B${CAT1}:$B${CAT2}", allow_blank=True,
                        showErrorMessage=True, errorTitle="Pick a category",
                        error="Choose a category from the list (rename categories in the Spending by Category table).")
dv_cat.add(f"E{TX1}:E{TX2}")
dv_paid = DataValidation(type="list", formula1=f'"{BOX},{CHECK}"', allow_blank=True)
dv_paid.add(f"N{BILL1}:N{BILL2}")
dv_paid.add(f"R{DEBT1}:R{DEBT2}")
dv_date = DataValidation(type="date", operator="greaterThan", formula1="36526", allow_blank=True,
                         showErrorMessage=True, errorTitle="Date", error="Please enter a date, e.g. 1/5/2027")
for rng in ["B7", "C7", "E7", f"E{INC1}:E{INC2}", f"K{BILL1}:K{BILL2}", f"O{BILL1}:O{BILL2}",
            f"Q{DEBT1}:Q{DEBT2}", f"B{TX1}:B{TX2}"]:
    dv_date.add(rng)
dv_num = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True,
                        showErrorMessage=True, errorTitle="Amount", error="Enter a positive amount, e.g. 125.50")
for rng in [f"C{INC1}:D{INC2}", f"L{BILL1}:M{BILL2}", f"C{CAT1}:C{CAT2}", f"K{SAV1}:M{SAV2}",
            f"K{DEBT1}:K{DEBT2}", f"M{DEBT1}:O{DEBT2}", f"G{TX1}:H{TX2}", "K11:K12"]:
    dv_num.add(rng)
for dv in (dv_cat, dv_date, dv_num) if GOOGLE else (dv_cat, dv_paid, dv_date, dv_num):
    ws.add_data_validation(dv)

# ── Conditional formatting ───────────────────────────────────────────────────
cf = ws.conditional_formatting
cfont = lambda c, b=True: Font(name=FONT, color=c, bold=b)
cfill = lambda c: PatternFill(start_color=c, end_color=c, fill_type="solid")
over = lambda rng, f: cf.add(rng, FormulaRule(formula=[f], font=cfont(CORAL)))

over("B10", "$B$10<0")
over("G7", 'LEFT($G$7,1)="▲"')
cf.add("G7", FormulaRule(formula=['LEFT($G$7,5)="Enter"'], font=cfont(MUTED)))
over("E13", "$E$13>$E$11")
over("E15", "$E$15<0")
over("G15", "$G$15<0")
over("J15", 'LEFT($J$15,1)="▲"')
cf.add("J15", FormulaRule(formula=['LEFT($J$15,5)="Enter"'], font=cfont(MUTED)))
# income difference
over(f"F{INC1}:F{INC_T}", f'AND(F{INC1}<>"",F{INC1}<0)')
cf.add(f"F{INC1}:F{INC_T}", FormulaRule(formula=[f'AND(F{INC1}<>"",F{INC1}>0)'], font=cfont(MINT)))
# bills: paid, overdue, unpaid
paid_b = f'$N{BILL1}={PAID}'
cf.add(f"N{BILL1}:N{BILL2}", FormulaRule(formula=[paid_b], font=Font(name=FONT, color=MINT, bold=True, size=13)))
cf.add(f"J{BILL1}:P{BILL2}", FormulaRule(
    formula=[f'AND($N{BILL1}<>{PAID},$K{BILL1}<>"",$K{BILL1}<TODAY(),OR(N($L{BILL1})>0,N($M{BILL1})>0))'],
    font=cfont(CORAL), fill=cfill("4A2C46"), stopIfTrue=True))
cf.add(f"J{BILL1}:M{BILL2}", FormulaRule(
    formula=[f'AND($N{BILL1}<>{PAID},OR(N($L{BILL1})>0,N($M{BILL1})>0))'], font=cfont(CORAL, False),
    fill=cfill(CORAL_TINT)))
cf.add(f"O{BILL1}:P{BILL2}", FormulaRule(
    formula=[f'AND($N{BILL1}<>{PAID},OR(N($L{BILL1})>0,N($M{BILL1})>0))'], font=cfont(CORAL, False),
    fill=cfill(CORAL_TINT)))
over("Q27:R28", "$Q$28>0")
# categories
over(f"E{CAT1}:E{CAT_T}", f"E{CAT1}<0")
over(f"H{CAT1}:H{CAT_T}", f'LEFT(H{CAT1},1)="▲"')
over(f"D{CAT1}:D{CAT2}", f"AND(N($C{CAT1})>=0,$D{CAT1}>N($C{CAT1}))")
# savings: completed goals
cf.add(f"J{SAV1}:R{SAV2}", FormulaRule(formula=[f"AND(N($K{SAV1})>0,$N{SAV1}>=$K{SAV1})"],
                                       font=cfont(MINT), fill=cfill(MINT_TINT)))
# debt
cf.add(f"R{DEBT1}:R{DEBT2}", FormulaRule(formula=[f'$R{DEBT1}={PAID}'],
                                         font=Font(name=FONT, color=MINT, bold=True, size=13)))
cf.add(f"J{DEBT1}:R{DEBT2}", FormulaRule(formula=[f"AND(N($K{DEBT1})>0,$P{DEBT1}=0)"],
                                         font=cfont(MINT), fill=cfill(MINT_TINT)))
cf.add(f"J{DEBT1}:Q{DEBT2}", FormulaRule(
    formula=[f'AND($R{DEBT1}<>{PAID},$Q{DEBT1}<>"",$Q{DEBT1}<TODAY(),$P{DEBT1}>0)'],
    font=cfont(CORAL), fill=cfill("4A2C46")))
over(f"O{DEBT1}:O{DEBT2}", f'AND($O{DEBT1}<>"",$O{DEBT1}<$M{DEBT1})')
# summary
over("G44:H51", 'OR(LEFT(G44,1)="▲",LEFT(G44,1)="▼")')
cf.add("G44:H51", FormulaRule(formula=['LEFT(G44,1)="○"'], font=cfont(YELLOW)))
over("E51", "$E$51<0")
cf.add("E51", FormulaRule(formula=["$E$51>0"], font=cfont(MINT)))
cf.add("B52:H52", FormulaRule(formula=['LEFT($B$52,1)="▲"'], font=cfont(BG), fill=cfill(CORAL)))
cf.add("B52:H52", FormulaRule(formula=['LEFT($B$52,1)="●"'], font=cfont(BG), fill=cfill(MINT)))
cf.add("B52:H52", FormulaRule(formula=['LEFT($B$52,3)="Add"'], font=cfont(MUTED, False)))
# transactions
over(f"I{TX1}:J{TX_T}", f'AND(I{TX1}<>"",I{TX1}<0)')
over(f"K{TX_T}", "TRUE")

# ── Charts ───────────────────────────────────────────────────────────────────

def rich(color=LIGHT, sz=900, bold=False):
    return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=CharacterProperties(
        sz=sz, b=bold, solidFill=color, latin=DFont(typeface=FONT))), endParaRPr=CharacterProperties())])


def px_w(sheet, c1, c2):
    return sum(int((sheet.column_dimensions[c].width or 8.43) * 7 + 5) for c in cols(c1, c2))


def px_h(sheet, r1, r2):
    return sum((sheet.row_dimensions[r].height or 15) * 96 / 72 for r in range(r1, r2 + 1))


def to_cm(px):
    return px / 96 * 2.54


def chart_frame(ch, bgc=ROW_A):
    ch.roundedCorners = False
    ch.graphical_properties = GraphicalProperties(solidFill=bgc)
    ch.graphical_properties.line.noFill = True
    ch.plot_area.graphicalProperties = GraphicalProperties(noFill=True)
    ch.plot_area.graphicalProperties.line.noFill = True


donut = DoughnutChart(holeSize=62)
donut.add_data(Reference(ws, min_col=11, min_row=7, max_row=13), titles_from_data=False)
donut.set_categories(Reference(ws, min_col=10, min_row=7, max_row=13))
s = donut.series[0]
for i, c in enumerate(alloc_colors):
    pt = DataPoint(idx=i)
    pt.graphicalProperties.solidFill = c
    pt.graphicalProperties.line.solidFill = ROW_A
    s.dPt.append(pt)
chart_frame(donut)
donut.legend.position = "r"
donut.legend.overlay = False
donut.legend.txPr = rich(LIGHT, 900)
donut.title = None
donut.width = to_cm(px_w(ws, "M", "R")) - 0.1
donut.height = to_cm(px_h(ws, 6, 15)) - 0.1
if not GOOGLE:
    ws.add_chart(donut, "M6")

bar = BarChart()
bar.type = "bar"
bar.grouping = "clustered"
bar.gapWidth = 60
bar.add_data(Reference(ws, min_col=3, max_col=4, min_row=28, max_row=CAT2), titles_from_data=True)
bar.set_categories(Reference(ws, min_col=2, min_row=CAT1, max_row=CAT2))
for ser, c in zip(bar.series, ["8E92C9", CORAL]):
    ser.graphicalProperties.solidFill = c
    ser.graphicalProperties.line.noFill = True
chart_frame(bar)
bar.x_axis.scaling.orientation = "maxMin"
bar.x_axis.delete = False
bar.y_axis.delete = False
bar.x_axis.txPr = rich(LIGHT, 800)
bar.y_axis.txPr = rich(MUTED, 800)
bar.y_axis.number_format = '$#,##0'
bar.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill=HDR))
bar.x_axis.spPr = GraphicalProperties(ln=LineProperties(solidFill=GRID))
bar.y_axis.spPr = GraphicalProperties(ln=LineProperties(noFill=True))
bar.legend.position = "t"
bar.legend.overlay = False
bar.legend.txPr = rich(LIGHT, 800)
bar.title = None
bar.width = to_cm(px_w(ws, "J", "R")) - 0.1
bar.height = to_cm(px_h(ws, 54, 64)) - 0.1
if not GOOGLE:
    ws.add_chart(bar, "J54")

# ── Weekly History sheet ─────────────────────────────────────────────────────
hs = wb.create_sheet("Weekly History")
paint_background(hs, "AC", H2 + 2)
hs.sheet_view.showGridLines = False
hs.column_dimensions["A"].width = 2
for c in cols("B", "AB"):
    hs.column_dimensions[c].width = 14
hs.column_dimensions["AC"].width = 2
hs["B2"] = "Weekly History"
hs["B2"].font = font(WHITE, 20, bold=True)
hs.row_dimensions[2].height = 32
hs["B3"] = ("Each payday, BEFORE clearing last week: select the highlighted THIS WEEK row (B6:AB6), Copy, click the first "
            "empty Date cell in the log below, then Paste Special ▸ Values (Ctrl+Shift+V in Google Sheets). "
            "Savings and debt balances on the budget read from this log.")
if GOOGLE:
    hs["B3"] = ("Budget ▸ Save this week to History (or Budget ▸ Start new week) copies the highlighted THIS WEEK row "
                "into the log below; saving the same week again updates its row. Savings and debt balances read from this log.")
hs["B3"].font = font(MUTED, 9, italic=True)

hist_cols = [
    ("Week start", f"={WBQ}B7", DATE),
    ("Week end", f"={WBQ}C7", DATE),
    ("Paycheck date", f'=IF(N({WBQ}E7)=0,{WBQ}B7,{WBQ}E7)', DATE),
    ("Paycheck", f"={WBQ}D{INC1}", CUR),
    ("Additional income", f"=SUM({WBQ}D{INC1+1}:D{INC2})", CUR),
    ("Total income", f"={WBQ}D{INC_T}", CUR),
    ("Bills paid", f"={WBQ}M{BILL_T}", CUR),
    ("Everyday spending", f"={WBQ}D{CAT_T}", CUR),
    ("Savings", f"={WBQ}M{SAV_T}", CUR),
    ("Debt payments", f"={WBQ}O{DEBT_T}", CUR),
    ("Total money out", "=SUM(H6:K6)", CUR),
    ("Money remaining", "=G6-L6", CUR),
    ("Planned spending", f"={WBQ}L{BILL_T}+{WBQ}C{CAT_T}", CUR),
    ("Actual spending", f"={WBQ}M{BILL_T}+{WBQ}D{CAT_T}", CUR),
    ("Over / under budget", "=N6-O6", CUR),
]
for i in range(7):
    hist_cols.append((f'="Saved: "&{WBQ}J{SAV1+i}', f"={WBQ}M{SAV1+i}", CUR))
for i in range(5):
    hist_cols.append((f'="Paid: "&{WBQ}J{DEBT1+i}', f"={WBQ}O{DEBT1+i}", CUR))
assert len(hist_cols) == 27

section(hs, 4, "B", "AB", "THIS WEEK  ·  LIVE FROM THE BUDGET  ·  COPY THIS ROW, PASTE AS VALUES BELOW", HDR, WHITE)
section(hs, 8, "B", "AB", "WEEKLY LOG", PURPLE)
for i, (title, formula, fmt) in enumerate(hist_cols):
    c = get_column_letter(2 + i)
    accent = MINT if i in (3, 4, 5) else CORAL if i in (6, 7, 13) else YELLOW if i == 8 or 15 <= i < 22 \
        else PURPLE if i == 9 or i >= 22 else LIGHT
    for hr in (5, 9):
        box(hs, f"{c}{hr}", bg=HDR, f=font(accent, 8, bold=True),
            align=Alignment(horizontal="center", vertical="center", wrap_text=True), border=BORDER, value=title)
        hs.row_dimensions[hr].height = 32
    box(hs, f"{c}6", bg="3D3F6B", f=font(WHITE, 10, bold=True), align=RIGHT, border=BORDER, fmt=fmt, value=formula)
    for r in range(H1, H2 + 1):
        box(hs, f"{c}{r}", bg=ROW_A if r % 2 == 0 else ROW_B, f=font(LIGHT, 10),
            align=CENTER if i < 3 else RIGHT, border=BORDER, fmt=fmt)
hs["B6"].alignment = CENTER
hs.row_dimensions[6].height = 24
hs.freeze_panes = "C10"
hcf = hs.conditional_formatting
hcf.add(f"P{H1}:P{H2}", FormulaRule(formula=[f'AND(P{H1}<>"",P{H1}<0)'], font=cfont(CORAL)))
hcf.add(f"M{H1}:M{H2}", FormulaRule(formula=[f'AND(M{H1}<>"",M{H1}<0)'], font=cfont(CORAL)))
hcf.add("P6", FormulaRule(formula=["P6<0"], font=cfont(CORAL)))
hcf.add(f"B{H1}:AB{H2}", FormulaRule(formula=[f'AND($B{H1}<>"",$B{H1}={WBQ}$B$7)'], fill=cfill("3D3F6B")))
hs[f"B{H2+1}"] = "Log holds two years of weeks. To add more, insert rows above the last log row."
hs[f"B{H2+1}"].font = font(MUTED, 8, italic=True)

# ── Monthly Overview sheet ───────────────────────────────────────────────────
ms = wb.create_sheet("Monthly Overview")
paint_background(ms, "N", 42)
ms.sheet_view.showGridLines = False
ms.column_dimensions["A"].width = 2
ms.column_dimensions["B"].width = 16
for c in cols("C", "L"):
    ms.column_dimensions[c].width = 15
ms["B2"] = "Monthly Overview"
ms["B2"].font = font(WHITE, 20, bold=True)
ms.row_dimensions[2].height = 32
ms["B3"] = "Totals every week saved in ‘Weekly History’, grouped by paycheck date. Change the year to look back."
ms["B3"].font = font(MUTED, 9, italic=True)
box(ms, "B4", f=font(MUTED, 9, bold=True), align=RIGHT, value="YEAR")
box(ms, "C4", bg=INPUT, f=font(WHITE, 12, bold=True), align=CENTER, border=BORDER, fmt="0", value="=YEAR(TODAY())")
input_ranges.append((ms, "C4"))
ms.row_dimensions[4].height = 24
section(ms, 6, "B", "L", "MONTH BY MONTH", HDR, WHITE)
mcols = [("Paychecks", None, "0;-0;\"–\""), ("Total income", "G", CUR), ("Bills paid", "H", CUR),
         ("Everyday spending", "I", CUR), ("Savings", "J", CUR), ("Debt payments", "K", CUR),
         ("Money remaining", "M", CUR), ("Planned spending", "N", CUR), ("Actual spending", "O", CUR),
         ("Over / under", "P", CUR)]
mh = [("B7", "Month", LEFT)] + [(f"{get_column_letter(3+i)}7", t, RIGHT) for i, (t, _, _) in enumerate(mcols)]
headers(ms, 7, mh)
HD = f"{HQ}$D${H1}:$D${H2}"
for m in range(12):
    r = 8 + m
    cell_style(ms, f"B{r}", row_idx=m, fmt="mmmm", value=f"=DATE($C$4,{m+1},1)", color=WHITE)
    for i, (t, hc, fmt) in enumerate(mcols):
        c = get_column_letter(3 + i)
        cond = f"(YEAR({HD})=$C$4)*(MONTH({HD})={m+1})"
        f = f"=SUMPRODUCT({cond})" if hc is None else f"=SUMPRODUCT({cond}*{HQ}${hc}${H1}:${hc}${H2})"
        cell_style(ms, f"{c}{r}", row_idx=m, fmt=fmt, align=RIGHT, value=f)
total_style(ms, "B20", align=LEFT, value="Year total")
total_style(ms, "B21", align=LEFT, value="Weekly average", color=LIGHT)
for i, (t, hc, fmt) in enumerate(mcols):
    c = get_column_letter(3 + i)
    total_style(ms, f"{c}20", fmt=fmt, value=f"=SUM({c}8:{c}19)")
    total_style(ms, f"{c}21", fmt=CUR if i else "0", color=LIGHT,
                value="" if i == 0 else f"=IF($C$20>0,{c}20/$C$20,0)")
mcf = ms.conditional_formatting
mcf.add("L8:L21", FormulaRule(formula=["L8<0"], font=cfont(CORAL)))
mcf.add("I8:I21", FormulaRule(formula=["I8<0"], font=cfont(CORAL)))
section(ms, 23, "B", "L", "INCOME VS SPENDING VS SAVINGS", HDR, WHITE)
box(ms, "B24:L40", bg=ROW_A)
mc = BarChart()
mc.type = "col"
mc.grouping = "clustered"
mc.gapWidth = 80
for col, color in [(4, MINT), (11, CORAL), (7, YELLOW)]:
    mc.add_data(Reference(ms, min_col=col, min_row=7, max_row=19), titles_from_data=True)
    mc.series[-1].graphicalProperties.solidFill = color
    mc.series[-1].graphicalProperties.line.noFill = True
mc.set_categories(Reference(ms, min_col=2, min_row=8, max_row=19))
chart_frame(mc)
mc.x_axis.number_format = "mmm"
mc.x_axis.delete = False
mc.y_axis.delete = False
mc.x_axis.txPr = rich(LIGHT, 800)
mc.y_axis.txPr = rich(MUTED, 800)
mc.y_axis.number_format = '$#,##0'
mc.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill=HDR))
mc.x_axis.spPr = GraphicalProperties(ln=LineProperties(solidFill=GRID))
mc.legend.position = "t"
mc.legend.overlay = False
mc.legend.txPr = rich(LIGHT, 800)
mc.title = None
mc.width = to_cm(px_w(ms, "B", "L")) - 0.1
mc.height = to_cm(px_h(ms, 24, 40)) - 0.1
if not GOOGLE:
    ms.add_chart(mc, "B24")

# ── How To Use sheet ─────────────────────────────────────────────────────────
gs = wb.create_sheet("How To Use")
paint_background(gs, "D", 60)
gs.sheet_view.showGridLines = False
gs.column_dimensions["A"].width = 2
gs.column_dimensions["B"].width = 6
gs.column_dimensions["C"].width = 110
gs["B2"] = "How To Use Your Weekly Paycheck Budget"
gs["B2"].font = font(WHITE, 20, bold=True)
gs.row_dimensions[2].height = 32
guide = [
    ("FIRST-TIME SETUP (once)", HDR, [
        "Rename any income source, bill, category, savings goal or debt by typing over its name.",
        "Enter the amounts that repeat every week: Expected income, bill Budgeted amounts, category Weekly budgets, "
        "savings Targets and Weekly contributions, debt Minimum and Planned payments, Emergency and Personal money.",
        "Savings ‘Starting balance’ = what each goal holds today. Debt ‘Starting balance’ = what you owe today. "
        "Type these once — from then on the sheet adds your logged weeks for you.",
    ]),
    ("EVERY PAYDAY", MINT, [
        "1. Save last week → ‘Weekly History’ tab: copy the highlighted THIS WEEK row, click the first empty Date cell "
        "in the log, Paste Special ▸ Values only.",
        "2. Clear last week → on ‘Weekly Budget’ click the Name Box (the small box left of the formula bar), type ClearWeek, "
        "press Enter, then press Delete. This empties only weekly entries: dates, actual income, bill payments, debt "
        "payments and the purchase log. Your names, budgets, goals and every formula stay.",
        "   In Google Sheets, the ClearWeek shortcut is not available: select the light input cells in those "
        "areas and press Delete instead.",
        "3. Type the new Week beginning, Week ending and Paycheck date, then your Actual received paycheck.",
    ]),
    ("DURING THE WEEK", CORAL, [
        f"Bills: type the Actual amount and Payment date, and choose {CHECK} in the Paid dropdown. Unpaid bills glow "
        "pink; bills past their due date turn darker.",
        "Purchases: log each one in the Expense Tracker (date, description, category from the dropdown, actual amount). "
        "Category totals, the bar chart and Left To Spend update instantly.",
        f"Debt: type each Actual payment and choose {CHECK} when paid. Remaining balance updates right away.",
    ]),
    ("WHAT THE NUMBERS MEAN", YELLOW, [
        "Left To Spend = income received − bills (actual, or budget if not yet paid) − savings contributions − debt "
        "payments (actual, or planned if not yet paid) − emergency money − everyday spending so far.",
        "Remaining money = income received − everything actually paid or spent this week.",
        "Unallocated money = income received − every planned dollar in the Allocation table. If it is negative, the "
        "allocation shows ▲ Over-allocated.",
        "Savings current balance = starting balance + all weekly contributions saved in Weekly History + this week. "
        "Debt current balance = starting balance − all payments saved in Weekly History.",
    ]),
    ("GOOD TO KNOW", PURPLE, [
        "Only the lighter cells are editable. The budget sheet is protected (no password) so formulas can’t be "
        "overwritten by accident. To change the layout: Review ▸ Unprotect Sheet.",
        "Colors: green = income · pink = expenses & bills · yellow = savings · purple = debt · lavender = overview.",
        "Monthly Overview groups the saved weeks by paycheck date; change the year cell to look back.",
        "Tip: to start fresh for a new year, keep the file as an archive and use Save As for a new copy.",
    ]),
]
if GOOGLE:
    guide[1] = ("EVERY PAYDAY", MINT, [
        "Top menu ▸ Budget ▸ Start new week. In one click it saves this week to ‘Weekly History’, clears last week’s "
        "entries (dates, actual income, bill and debt payments, Paid boxes, purchase log) and moves the dates forward "
        "7 days. Your names, budgets, goals and every formula stay.",
        "Then check the new dates and type your Actual received paycheck.",
        "Doing it in steps instead: Budget ▸ Save this week to History, then Budget ▸ Clear purchases only and "
        "Budget ▸ Uncheck all Paid boxes, then type the new dates.",
    ])
    guide[2] = ("DURING THE WEEK", CORAL, [
        "Bills: type the Actual amount and Payment date, and tick the Paid checkbox. Unpaid bills glow pink; bills "
        "past their due date turn darker.",
        "Purchases: log each one in the Expense Tracker (date, description, category from the dropdown, actual amount). "
        "Category totals, the bar chart and Left To Spend update instantly.",
        "Debt: type each Actual payment and tick Paid. Remaining balance updates right away.",
    ])
    guide[4] = ("GOOD TO KNOW", PURPLE, [
        "Only type in the lighter cells — the darker cells hold formulas. Overwrote one by accident? Edit ▸ Undo, or "
        "File ▸ Version history to roll back.",
        "Colors: green = income · pink = expenses & bills · yellow = savings · purple = debt · lavender = overview.",
        "Monthly Overview groups the saved weeks by paycheck date; change the year cell to look back.",
        "Budget ▸ Redraw checkboxes & charts repeats the setup if a checkbox or chart ever goes missing.",
    ])
    guide.insert(0, ("INSTALL IN GOOGLE SHEETS (once, about 2 minutes)", HDR, [
        "1. Upload Weekly-Paycheck-Budget-Google.xlsx to Google Drive, open it, then File ▸ Save as Google Sheets. "
        "Work in that new Google Sheets copy from now on.",
        "2. Extensions ▸ Apps Script. Delete the starter code, paste in everything from budget-menu.gs, and click Save.",
        "3. In the Apps Script toolbar pick the function ‘setup’ and click Run. Approve the permission prompt "
        "(the script only works inside this spreadsheet).",
        "4. Go back to the spreadsheet and reload the page. The Paid columns are now real checkboxes, the charts are "
        "drawn, and a ‘Budget’ menu sits in the top bar.",
    ]))
r = 4
for title, accent, lines in guide:
    section(gs, r, "B", "C", title, accent, WHITE if accent == HDR else BG)
    r += 1
    for line in lines:
        box(gs, f"B{r}", bg=ROW_A, f=font(accent if accent != HDR else MUTED, 10, bold=True), align=CENTER, value="›")
        box(gs, f"C{r}", bg=ROW_A, f=font(LIGHT, 10), value=line,
            align=Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1))
        gs.row_dimensions[r].height = 18 * max(1, (len(line) // 120) + 1) + 6
        r += 1
    r += 1

# ── Protection, names, print setup ───────────────────────────────────────────
for sheet, rng in input_ranges:
    cells = sheet[rng] if ":" in rng else [[sheet[rng]]]
    for row in cells:
        for cell in row:
            cell.protection = Protection(locked=False)
for sheet in (() if GOOGLE else (ws, ms)):
    sheet.protection.sheet = True
    sheet.protection.formatColumns = False
    sheet.protection.formatRows = False
    sheet.protection.formatCells = False

clear_areas = ["$B$7", "$C$7:$D$7", "$E$7:$F$7", f"$D${INC1}:$E${INC2}", f"$M${BILL1}:$O${BILL2}",
               f"$O${DEBT1}:$O${DEBT2}", f"$R${DEBT1}:$R${DEBT2}", f"$B${TX1}:$H${TX2}", f"$K${TX1}:$R${TX2}"]
if not GOOGLE:
    wb.defined_names["ClearWeek"] = DefinedName("ClearWeek", attr_text=",".join(WBQ + a for a in clear_areas))

for sheet, area, land in [(ws, f"A1:S{TX_T+1}", True), (hs, f"A1:AC{H2}", True), (ms, "A1:M41", True),
                          (gs, "A1:D40", False)]:
    sheet.print_area = area
    sheet.page_setup.orientation = "landscape" if land else "portrait"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.sheet_properties.tabColor = {ws: MINT, hs: PURPLE, ms: YELLOW, gs: CORAL}[sheet]

if GOOGLE:
    import json, pathlib
    PLACEHOLDER = "Chart appears after setup (see How To Use)"
    for sheet, cell in [(ws, "N10"), (ws, "L58"), (ms, "F31")]:
        sheet[cell] = PLACEHOLDER
        sheet[cell].font = font(MUTED, 9, italic=True)
    hx = lambda c: "#" + c
    cfg = {
        "budget": WB_NAME, "history": "Weekly History", "monthly": "Monthly Overview",
        "paidRanges": [f"N{BILL1}:N{BILL2}", f"R{DEBT1}:R{DEBT2}"],
        "clearRanges": ["B7", "C7:D7", "E7:F7", f"D{INC1}:E{INC2}", f"M{BILL1}:M{BILL2}", f"O{BILL1}:O{BILL2}",
                        f"O{DEBT1}:O{DEBT2}"],
        "purchaseRanges": [f"B{TX1}:H{TX2}", f"K{TX1}:R{TX2}"],
        "dates": {"start": "B7", "end": "C7", "pay": "E7"},
        "liveRow": "B6:AB6", "logRange": f"B{H1}:AB{H2}",
        "placeholders": [[WB_NAME, "N10"], [WB_NAME, "L58"], ["Monthly Overview", "F31"]],
        "colors": {"bg": hx(ROW_A), "text": hx(LIGHT), "muted": hx(MUTED), "grid": hx(HDR),
                   "alloc": [hx(c) for c in alloc_colors], "budget": "#8E92C9", "coral": hx(CORAL),
                   "mint": hx(MINT), "yellow": hx(YELLOW)},
        "charts": {
            "donut": {"range": "J6:K13", "row": 6, "col": 13,
                      "w": int(px_w(ws, "M", "R")) - 4, "h": int(px_h(ws, 6, 15)) - 4},
            "bar": {"range": f"B28:D{CAT2}", "row": 54, "col": 10,
                    "w": int(px_w(ws, "J", "R")) - 4, "h": int(px_h(ws, 54, 64)) - 4},
            "monthly": {"ranges": ["B7:B19", "D7:D19", "K7:K19", "G7:G19"], "row": 24, "col": 2,
                        "w": int(px_w(ms, "B", "L")) - 4, "h": int(px_h(ms, 24, 40)) - 4},
        },
    }
    here = pathlib.Path(__file__).parent
    tpl = (here / "apps_script_template.gs").read_text()
    gs_out = pathlib.Path(OUT).with_name("budget-menu.gs")
    gs_out.write_text(tpl.replace("/*CONFIG*/{}", json.dumps(cfg, indent=2, ensure_ascii=False)))
    print("saved", gs_out)

ws.sheet_view.selection[0].activeCell = "B7"
ws.sheet_view.selection[0].sqref = "B7"
wb.active = 0
wb.save(OUT)
print("saved", OUT)
