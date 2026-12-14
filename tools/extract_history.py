"""Extract hand-categorized spending rows from the yearly Finances_YYYY.xlsx workbooks.

Usage: python extract_history.py SOURCE_DIR OUTPUT_DIR

Reads SOURCE_DIR/Finances_YYYY.xlsx (read-only, not recursive) and writes
historical_labels.csv and top_merchants.md to OUTPUT_DIR. Category names are
mapped with ../rules/category_aliases.csv and checked against ../rules/categories.csv.
"""
import argparse
import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl
from openpyxl.utils import range_boundaries

RULES = Path(__file__).resolve().parent.parent / "rules"
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
# "Jan", "April", "Sept", or with a two-digit year suffix such as "Feb 23"
SHEET_RE = re.compile(
    r"^(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+(\d{2}))?$",
    re.I,
)
NON_CATEGORY = {"item", "amount", "date"}
TOP_N = 15


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def load_aliases():
    valid = {r["name"] for r in read_csv(RULES / "categories.csv")}
    aliases = {r["old_name"].strip().lower(): r["category"].strip()
               for r in read_csv(RULES / "category_aliases.csv")}
    bad = set(aliases.values()) - valid
    if bad:
        raise SystemExit(f"Aliases point to unknown categories: {sorted(bad)}")
    return aliases


def read_sheet(ws, ws_formulas, aliases, label, problems):
    """Return the transaction rows of one month sheet."""
    for name in ws.tables:
        c1, r1, c2, r2 = range_boundaries(ws.tables[name].ref)
        header = [str(ws.cell(r1, c).value or "").strip() for c in range(c1, c2 + 1)]
        cols = {h.lower(): c1 + i for i, h in enumerate(header)}
        if "item" in cols and "amount" in cols:
            break
    else:
        problems.append(f"{label}: no table with Item and Amount columns")
        return []

    rows = []
    for r in range(r1 + 1, r2 + 1):
        item = str(ws.cell(r, cols["item"]).value or "").strip()
        amount = ws.cell(r, cols["amount"]).value
        marked = []
        for i, h in enumerate(header):
            if h.lower() in NON_CATEGORY:
                continue
            value = ws.cell(r, c1 + i).value
            if value is None or not str(value).strip():
                continue
            if str(value).strip().lower() != "x":
                problems.append(f"{label} row {r}: unexpected value {value!r} in column {h}")
                continue
            marked.append(h)

        if amount is None:
            formula = ws_formulas.cell(r, cols["amount"]).value
            if formula is not None:
                problems.append(f"{label} row {r} ({item!r}): formula has no cached value, skipped")
            elif item or marked:
                problems.append(f"{label} row {r} ({item!r}): no amount, skipped")
            continue
        if not isinstance(amount, (int, float)):
            problems.append(f"{label} row {r} ({item!r}): non-numeric amount {amount!r}, skipped")
            continue
        if not item:
            problems.append(f"{label} row {r}: amount {amount} has no item name (kept)")

        category = ""
        if len(marked) == 1:
            category = aliases.get(marked[0].lower(), "")
            if not category:
                problems.append(f"{label} row {r}: no alias for column {marked[0]!r}")
        rows.append({"item": item, "amount": round(amount, 2), "category": category,
                     "source_column": ";".join(marked), "marks": len(marked)})
    return rows


def extract(source, aliases, problems):
    sheets = []  # (workbook_year, year, month, sheet_name, rows)
    for path in sorted(source.glob("Finances_*.xlsx")):
        match = re.fullmatch(r"Finances_(\d{4})\.xlsx", path.name)
        if not match:
            continue
        book_year = int(match.group(1))
        values = openpyxl.load_workbook(path, data_only=True)
        formulas = openpyxl.load_workbook(path, data_only=False)
        for ws in values.worksheets:
            m = SHEET_RE.match(ws.title.strip())
            if not m:
                continue
            month = MONTHS.index(m.group(1)[:3].lower()) + 1
            year = 2000 + int(m.group(2)) if m.group(2) else book_year
            rows = read_sheet(ws, formulas[ws.title], aliases,
                              f"{path.name} '{ws.title}'", problems)
            sheets.append((book_year, year, month, ws.title, rows))

    # The 2023 workbook ends with copies of Jan/Feb of the following year. When a
    # sheet's rows are identical to the same month in the next workbook, keep only
    # the later one.
    def signature(rows):
        return [(r["item"].lower(), r["amount"], r["source_column"].lower()) for r in rows]

    by_key = {(book, month, name): rows for book, _, month, name, rows in sheets}
    out = []
    for book, year, month, name, rows in sheets:
        later = by_key.get((book + 1, month, name))
        if rows and later and signature(rows) == signature(later):
            problems.append(f"Finances_{book}.xlsx '{name}': identical to the sheet in "
                            f"Finances_{book + 1}.xlsx, skipped {len(rows)} duplicate rows")
            continue
        out.extend({"year": year, "month": month, **r} for r in rows)
    out.sort(key=lambda r: (r["year"], r["month"]))  # stable: keeps sheet row order
    return out


def normalize(item):
    return " ".join(item.lower().split())


def cell(text):
    return text.replace("|", "\\|") or "(blank)"


def merchants_report(rows):
    stats = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))
    for r in rows:
        if r["category"]:
            s = stats[r["category"]][normalize(r["item"])]
            s[0] += 1
            s[1] += r["amount"]

    lines = ["# Top merchants by category", ""]
    for category in sorted(stats, key=lambda c: -sum(s[0] for s in stats[c].values())):
        items = stats[category]
        lines += [f"## {category} ({sum(s[0] for s in items.values())} rows, "
                  f"total {sum(s[1] for s in items.values()):,.2f})", "",
                  "| Item | Count | Total |", "|---|---:|---:|"]
        top = sorted(items.items(), key=lambda kv: (-kv[1][0], -kv[1][1], kv[0]))[:TOP_N]
        lines += [f"| {cell(name)} | {n} | {total:,.2f} |" for name, (n, total) in top]
        lines.append("")

    per_item = defaultdict(Counter)
    for category, items in stats.items():
        for name, (n, _) in items.items():
            per_item[name][category] = n
    mixed = sorted(((n, c) for n, c in per_item.items() if len(c) > 1),
                   key=lambda kv: (-sum(kv[1].values()), kv[0]))
    lines += [f"## Items assigned to more than one category ({len(mixed)})", "",
              "| Item | Categories (row count) |", "|---|---|"]
    lines += [f"| {cell(name)} | " + ", ".join(f"{c} ({n})" for c, n in counts.most_common()) + " |"
              for name, counts in mixed]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source_dir", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()

    problems = []
    rows = extract(args.source_dir, load_aliases(), problems)
    if not rows:
        raise SystemExit(f"No transaction rows found in {args.source_dir}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    fields = ["year", "month", "item", "amount", "category", "source_column"]
    with open(args.output_dir / "historical_labels.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows({**r, "amount": f"{r['amount']:.2f}"} for r in rows)
    (args.output_dir / "top_merchants.md").write_text(merchants_report(rows), encoding="utf-8")

    print(f"Total rows: {len(rows)}")
    for year, n in sorted(Counter(r["year"] for r in rows).items()):
        months = sorted({r["month"] for r in rows if r["year"] == year})
        print(f"  {year}: {n} rows, months {months}")
    print(f"Rows with no x mark: {sum(r['marks'] == 0 for r in rows)}")
    print(f"Rows with multiple x marks: {sum(r['marks'] > 1 for r in rows)}")
    print(f"Problems ({len(problems)}):")
    for p in problems:
        print(f"  {p}")


if __name__ == "__main__":
    main()
