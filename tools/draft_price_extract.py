"""Pull sale rows out of private workbooks and pastes for the price-rule tests (JEG-2290).

Reads files kept outside the repo and writes data/private/jeg2290/raw.json
(git-ignored). Buyers become numbers; no team or person name is written.
Needs openpyxl.

  python3 tools/draft_price_extract.py --uso26 paste.txt --uso25 joined.csv --values25 values.csv
      --keeper auction.txt --keeper-book book.xlsm --book22 book.xlsm --yahoo26 <dir of yahoo-auction-*.json>
"""
import argparse
import csv
import glob
import json
import re
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data" / "private" / "jeg2290" / "raw.json"
POS = {"DEF": "DST", "D/ST": "DST"}


def numbered(sales):
    ids = {}
    for sale in sales:
        name = sale.pop("team", None)
        sale["buyer"] = None if not name else ids.setdefault(str(name).strip().lower(), len(ids))
    return sales


def book(path):
    import openpyxl
    rows = list(openpyxl.load_workbook(path, read_only=True, data_only=True)["Auction"].iter_rows(max_col=20, values_only=True))
    top = next(i for i, r in enumerate(rows) if r and r[0] == "Player")
    at = {n: i for i, n in enumerate(rows[top]) if n}
    site = next(n for n in at if n in ("ESPN $", "Yahoo $"))
    out = []
    for r in rows[top + 1:]:
        if r[0]:
            paid = r[at["Paid"]]
            out.append({"name": r[0], "pos": POS.get(r[at["Pos"]], r[at["Pos"]]), "price": paid if isinstance(paid, (int, float)) and paid > 0 else None,
                        "team": r[at["Drafted By?"]], "value": r[at["Projected $"]], "site": r[at[site]]})
    return out


def main():
    ap = argparse.ArgumentParser()
    for a in ("uso26", "uso25", "values25", "keeper", "keeper-book", "book22", "yahoo26"):
        ap.add_argument("--" + a, required=True)
    a = ap.parse_args()
    raw = {}
    raw["uso26"] = numbered([
        {"name": m[1], "pos": POS.get(m[2], m[2]), "price": int(m[3]), "team": m[4]}
        for m in re.finditer(r"^\d+\.\t(.+?) \(\S+ - (\w+)\)\t\$(\d+)\t(.+)$", Path(a.uso26).read_text(), re.M)])
    with open(a.uso25, encoding="utf-8-sig") as f:
        raw["uso25"] = numbered([{"name": r["Player"], "pos": POS.get(r["Position"], r["Position"]), "price": int(r["Salary"]), "team": r["Fantasy Team"],
                                  "pick": int(r["Pick"])} for r in csv.DictReader(f)])
    with open(a.values25, encoding="utf-8-sig") as f:
        raw["site25"] = [{"name": r["Player"], "pos": POS.get(r["Pos"], r["Pos"]), "site": float(r["Yahoo $"] or 0), "value": float(r["Pre Inflation $"] or 0)}
                         for r in csv.DictReader(f)]
    raw["keeper"] = [{"name": m[1], "pos": POS.get(m[2], m[2]), "keeper": bool(m[3]), "price": int(m[4])}
                     for m in re.finditer(r"^\d+\t(.+?)\t\S+ - (\w+)\t(\(K\)\t)?\$(\d+)$", Path(a.keeper).read_text(), re.M)]
    raw["keeperBook"] = numbered([r for r in book(a.keeper_book) if r["price"]])
    raw["book22"] = numbered(book(a.book22))
    raw["yahoo26"] = []
    for f in sorted(glob.glob(a.yahoo26 + "/yahoo-auction-*.json")):
        for p in json.load(open(f))["fantasy_content"]["league"]["players"]:
            p = p.get("player", p)
            cost = p.get("average_auction_cost")
            raw["yahoo26"].append({"name": p["name"]["full"], "pos": POS.get(p["primary_position"], p["primary_position"]),
                                   "site": float(cost) if cost not in (None, "-", "") else 0.0, "projected": float(p.get("projected_auction_value") or 0)})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(raw))
    for k, rows in raw.items():
        print(k, len(rows), "paid", sum(r.get("price") or 0 for r in rows), "buyers", len({r.get("buyer") for r in rows} - {None}))


if __name__ == "__main__":
    main()
