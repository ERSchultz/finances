"""exports/Finances_view.xlsx: a read-only Excel view of the database.

Regenerated after every sync and review. Do not edit it; fix categories through `review`.
The Month sheet is driven by SUMIFS formulas over the Transactions sheet, so changing the month
picker recalculates in Excel.
"""
import os
from datetime import datetime

from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from . import categorize, config, networth

MONEY = '#,##0.00;[Red]-#,##0.00'
HEAD = PatternFill("solid", fgColor="DDE6F0")
GROUP = PatternFill("solid", fgColor="EEF2F7")
BOLD = Font(bold=True)
# Transactions sheet columns (the CSV's, plus a numeric month key for reliable SUMIFS matching).
T = {"date": "A", "month": "B", "amount": "C", "category": "F", "group": "H", "kind": "I",
     "counts": "J", "key": "L"}


def workbook_file():
    return config.EXPORT_DIR / "Finances_view.xlsx"


def month_key(month: str) -> int:
    return int(month[:4]) * 100 + int(month[5:7])


def _col(name: str) -> str:
    return f"Transactions!${T[name]}:${T[name]}"


def _sum(key_cell: str, **where) -> str:
    """SUMIFS of spending for the month in `key_cell`, filtered by category/group/kind."""
    parts = [_col("amount"), _col("key"), key_cell, _col("counts"), "1"]
    for field, value in where.items():
        parts += [_col(field), f'"{value}"']
    return f"SUMIFS({', '.join(parts)})"


def _layout(used: set) -> list[tuple]:
    """Spending rows (label, indent, kind, group, category, target).

    A group's own "(other)" row appears only if some transaction is categorized exactly there.
    """
    cats = categorize.read_rules("categories.csv")
    rows = []
    for top in (c for c in cats if c["kind"] == "spending" and c["budget_group"] == c["name"]):
        members = [c for c in cats if c["kind"] == "spending" and c["budget_group"] == top["name"]]
        target = float(top["monthly_target"]) if top["monthly_target"] else None
        rows.append((top["name"], 0, "group", top["name"], None, target))
        if len(members) > 1:
            for c in (m for m in members if m["name"] != top["name"] or m["name"] in used):
                label = f"{c['name']} (other)" if c["name"] == top["name"] else c["name"]
                rows.append((label, 1, "category", top["name"], c["name"], None))
    return rows


def _income_target() -> float | None:
    """Monthly take-home from categories.csv. Actual deposits are bi-weekly, so months look uneven."""
    for c in categorize.read_rules("categories.csv"):
        if c["kind"] == "income" and c["monthly_target"]:
            return float(c["monthly_target"])
    return None


def _full_months(rows, months) -> list[str]:
    """Months to compare side by side: drop the first one if our data starts partway through it."""
    first = min((r[0] for r in rows), default=None)
    if first and first.day > 1 and months and months[0] == first.strftime("%Y-%m"):
        return months[1:]
    return months


def write(rows: list[list], last_sync: int | None = None, balances: tuple | None = None) -> None:
    """`balances` is (networth.accounts_now(...), networth.history(...)); omit for no Net worth sheet."""
    months = sorted({r[1] for r in rows})
    wb = Workbook()
    used = {r[5] for r in rows}
    _month_sheet(wb.active, rows, months, last_sync, used)
    _matrix_sheet(wb.create_sheet("By month"), _full_months(rows, months), used)
    if balances and balances[1]:
        _net_worth_sheet(wb.create_sheet("Net worth"), *balances)
    _transactions_sheet(wb.create_sheet("Transactions"), rows)
    path = workbook_file()
    temp = path.with_name("~" + path.name)
    wb.save(temp)
    try:
        os.replace(temp, path)
    except PermissionError:
        temp.unlink(missing_ok=True)
        raise


def _month_sheet(ws, rows, months, last_sync, used):
    ws.title = "Month"
    layout = _layout(used)
    latest = months[-1] if months else datetime.now().strftime("%Y-%m")
    ws["A1"], ws["A1"].font = "Monthly view", Font(bold=True, size=14)
    ws["A3"], ws["B3"] = "Month", latest
    ws["B3"].font, ws["B3"].fill = BOLD, PatternFill("solid", fgColor="FFF2CC")
    ws["A4"], ws["B4"] = "Compared with", '=IF(MOD(B5,100)=1,TEXT(B5-89,"0000-00"),TEXT(B5-1,"0000-00"))'
    ws["A5"] = "(month keys)"
    ws["B5"] = '=VALUE(LEFT(B3,4))*100+VALUE(MID(B3,6,2))'
    ws["C5"] = '=IF(MOD(B5,100)=1,B5-89,B5-1)'
    for cell in ("A5", "B5", "C5"):
        ws[cell].font = Font(color="999999", size=8)
    when = datetime.fromtimestamp(last_sync).strftime("%Y-%m-%d %H:%M") if last_sync else "never"
    ws["E3"], ws["F3"] = "Bank data as of", when
    ws["E4"] = "Read-only view. Fix categories with: simplefin_sync.py review"
    ws["E4"].font = Font(italic=True, color="777777")
    if months:
        picker = DataValidation(type="list", formula1='"' + ",".join(reversed(months[-24:])) + '"',
                                allow_blank=False)
        ws.add_data_validation(picker)
        picker.add("B3")
    head = 7
    for col, text in zip("ABCDEF", ("Category", "Month", "Prior month", "Change", "Target", "Remaining")):
        ws[f"{col}{head}"], ws[f"{col}{head}"].font, ws[f"{col}{head}"].fill = text, BOLD, HEAD
    row, group_rows = head + 1, []
    for label, indent, kind, group, category, target in layout:
        where = {"group": group} if kind == "group" else {"category": category}
        ws[f"A{row}"] = label
        ws[f"A{row}"].alignment = Alignment(indent=2 * indent)
        ws[f"B{row}"] = "=" + _sum("$B$5", kind="spending", **where)
        ws[f"C{row}"] = "=" + _sum("$C$5", kind="spending", **where)
        ws[f"D{row}"] = f"=B{row}-C{row}"
        if kind == "group":
            group_rows.append(row)
            for col in "ABCDEF":
                ws[f"{col}{row}"].fill, ws[f"{col}{row}"].font = GROUP, BOLD
            if target:
                ws[f"E{row}"], ws[f"F{row}"] = target, f"=E{row}-B{row}"
        row += 1
    total = row
    ws[f"A{total}"] = "Total spending"
    for col in "BCD":
        ws[f"{col}{total}"] = "=" + "+".join(f"{col}{r}" for r in group_rows)
    for col in "ABCDEF":
        ws[f"{col}{total}"].font = BOLD
    ws[f"A{total + 2}"] = "Uncategorized, not counted"
    ws[f"B{total + 2}"] = (f'=SUMIFS({_col("amount")}, {_col("key")}, $B$5, {_col("counts")}, 1, '
                           f'{_col("category")}, "Uncategorized")')
    ws[f"C{total + 2}"] = (f'=COUNTIFS({_col("key")}, $B$5, {_col("counts")}, 1, '
                           f'{_col("category")}, "Uncategorized")&" transactions"')
    for r in range(head + 1, total + 3):
        for col in "BCDEF":
            ws[f"{col}{r}"].number_format = MONEY
    ws.conditional_formatting.add(f"F{head + 1}:F{total}", CellIsRule(
        operator="lessThan", formula=["0"], font=Font(color="C00000", bold=True)))
    ws.column_dimensions["A"].width = 30
    for col in "BCDEF":
        ws.column_dimensions[col].width = 14
    ws.column_dimensions["E"].width = 18
    ws.freeze_panes = f"A{head + 1}"


def _matrix_sheet(ws, months, used):
    layout = _layout(used)
    ws["A1"], ws["A1"].font = "Spending by month", Font(bold=True, size=14)
    target = _income_target()
    if target:
        ws["A2"], ws["B2"] = "Monthly income target", target
        ws["B2"].number_format = MONEY
        ws["A2"].font = Font(italic=True, color="777777")
    ws["A3"], ws["A3"].font, ws["A3"].fill = "Category", BOLD, HEAD
    for i, month in enumerate(months):
        cell = ws.cell(row=3, column=2 + i, value=month_key(month))
        cell.number_format, cell.font, cell.fill = '0000"-"00', BOLD, HEAD
        cell.alignment = Alignment(horizontal="right")
    row, group_rows = 4, []
    for label, indent, kind, group, category, _ in layout:
        where = {"group": group} if kind == "group" else {"category": category}
        ws[f"A{row}"] = label
        ws[f"A{row}"].alignment = Alignment(indent=2 * indent)
        for i in range(len(months)):
            col = ws.cell(row=3, column=2 + i).column_letter
            ws[f"{col}{row}"] = "=" + _sum(f"{col}$3", kind="spending", **where)
            ws[f"{col}{row}"].number_format = MONEY
            if kind == "group":
                ws[f"{col}{row}"].fill, ws[f"{col}{row}"].font = GROUP, BOLD
        if kind == "group":
            group_rows.append(row)
            ws[f"A{row}"].fill, ws[f"A{row}"].font = GROUP, BOLD
        row += 1
    ws[f"A{row}"] = "Total spending"
    for i in range(len(months)):
        col = ws.cell(row=3, column=2 + i).column_letter
        ws[f"{col}{row}"] = "=" + "+".join(f"{col}{r}" for r in group_rows)
        ws[f"{col}{row}"].number_format, ws[f"{col}{row}"].font = MONEY, BOLD
    ws[f"A{row}"].font = BOLD
    if target:
        ws[f"A{row + 1}"] = "Savings (target income - spending)"
        ws[f"A{row + 1}"].font = BOLD
        for i in range(len(months)):
            col = ws.cell(row=3, column=2 + i).column_letter
            ws[f"{col}{row + 1}"] = f"=$B$2-{col}{row}"
            ws[f"{col}{row + 1}"].number_format, ws[f"{col}{row + 1}"].font = MONEY, BOLD
    ws.column_dimensions["A"].width = 34
    for i in range(len(months)):
        ws.column_dimensions[ws.cell(row=3, column=2 + i).column_letter].width = 13
    ws.freeze_panes = "B4"


def _net_worth_sheet(ws, accounts, history):
    ws["A1"], ws["A1"].font = "Net worth", Font(bold=True, size=14)
    ws["A2"] = f"Latest balances as of {history[-1][0]}. Debts are negative. Cash and Venmo not included."
    ws["A2"].font = Font(italic=True, color="777777")
    row = 4
    for col, text in zip("ABCDE", ("Account", "Bank", "Balance", "Last seen", "Type")):
        ws[f"{col}{row}"], ws[f"{col}{row}"].font, ws[f"{col}{row}"].fill = text, BOLD, HEAD
    first = row + 1
    for kind, org, name, day, cents in accounts:
        row += 1
        ws[f"A{row}"], ws[f"B{row}"], ws[f"C{row}"], ws[f"D{row}"], ws[f"E{row}"] = (
            name, org, cents / 100, day, kind)
        ws[f"C{row}"].number_format = MONEY
    row += 1
    ws[f"A{row}"], ws[f"C{row}"] = "Net worth", f"=SUM(C{first}:C{row - 1})"
    ws[f"C{row}"].number_format = MONEY
    for col in "ABCDE":
        ws[f"{col}{row}"].font = BOLD
    row += 3
    ws[f"A{row - 1}"], ws[f"A{row - 1}"].font = "History", BOLD
    sections = [name for name, _ in networth.SECTIONS if any(h[1][name] for h in history)]
    head = row
    for col, text in zip("ABCDEFG", ["Date", *sections, "Net worth"]):
        ws[f"{col}{head}"], ws[f"{col}{head}"].font, ws[f"{col}{head}"].fill = text, BOLD, HEAD
    for day, parts, total in history:
        row += 1
        ws[f"A{row}"] = day
        for i, name in enumerate(sections):
            ws.cell(row=row, column=2 + i, value=parts[name] / 100).number_format = MONEY
        ws.cell(row=row, column=2 + len(sections), value=total / 100).number_format = MONEY
    if len(history) > 1:
        chart = LineChart()
        chart.title, chart.height, chart.width = "Net worth", 8, 18
        total_col = 2 + len(sections)
        chart.add_data(Reference(ws, min_col=total_col, min_row=head, max_row=row), titles_from_data=True)
        chart.set_categories(Reference(ws, min_col=1, min_row=head + 1, max_row=row))
        ws.add_chart(chart, "I4")
    ws.column_dimensions["A"].width = 40
    for col, width in zip("BCDE", (20, 14, 14, 14)):
        ws.column_dimensions[col].width = width
    for col in "FG":
        ws.column_dimensions[col].width = 14


def _transactions_sheet(ws, rows):
    from .export import FIELDS
    ws.append(FIELDS + ["month_key"])
    for r in rows:
        ws.append([*r, month_key(r[1])])
    for cell in ws[1]:
        cell.font, cell.fill = BOLD, HEAD
    for r in range(2, len(rows) + 2):
        ws[f"A{r}"].number_format = "yyyy-mm-dd"
        ws[f"C{r}"].number_format = MONEY
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"
    for col, width in zip("ABCDEFGHIJKL", (11, 9, 11, 30, 48, 16, 10, 10, 10, 8, 20, 10)):
        ws.column_dimensions[col].width = width
