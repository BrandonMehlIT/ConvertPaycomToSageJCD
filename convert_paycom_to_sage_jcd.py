#!/usr/bin/env python3
"""
convert_paycom_to_sage_jcd.py

Converts a Paycom "Direct Summary Expense Timberline" CSV export into a Sage 300 CRE Job Cost
Direct Costs import file (commonly saved with .JCD extension).

This version matches your historical Sage import behavior:
  - LU carries Wages + Hours (only cost type with Units)
  - LD carries Union Fringe
  - LT carries Employer Payroll Taxes
  - LW carries Direct Insurance

Usage:
  python convert_paycom_to_sage_jcd.py --input paycom.csv --output out.JCD --post-date 01-07-2026
"""

import argparse
import os
import re
import datetime
import pandas as pd

MONEY_COLS = ["Reg Pay","OT Pay","Union_Fringe(TR1)","Payroll Taxes","Direct Insurance_JQ"]

def infer_post_date(path: str) -> str:
    base = os.path.basename(path)
    m6 = re.search(r'_(\d{6})\.csv$', base)
    m8 = re.search(r'_(\d{8})\.csv$', base)
    if m8:
        dt = datetime.datetime.strptime(m8.group(1), "%m%d%Y").date()
    elif m6:
        dt = datetime.datetime.strptime(m6.group(1), "%m%d%y").date()
    else:
        dt = datetime.date.today()
    return dt.strftime("%m-%d-%Y")

def clean_money(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series.astype(str).str.replace(",", "", regex=False), errors="coerce").fillna(0.0)

def fmt_012_2(x: float) -> str:
    return f"{float(x):012.2f}"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=None, help="Paycom CSV export path")
    ap.add_argument("--output", required=None, help="Output Sage import file path (.JCD or .csv)")
    ap.add_argument("--post-date", default=None, help="Posting/Transaction date in MM-DD-YYYY. Defaults inferred from filename.")
    ap.add_argument("--gl", default="2999", help="GL account (default: 2999)")
    ap.add_argument("--cost-code", default="2999", help="Cost code/category (default: 2999)")
    ap.add_argument("--trans-type", type=int, default=2, help="Transaction type (default: 2)")
    args = ap.parse_args()

    # Determine input file
    if args.input:
        input_path = args.input
    else:
        # Look for first CSV in current directory
        csv_files = [f for f in os.listdir(".") if f.lower().endswith(".csv")]
        if not csv_files:
            raise SystemExit("No CSV files found in current directory.")
        input_path = csv_files[0]
        print(f"Auto-detected input file: {input_path}")

    # Determine output file
    if args.output:
        output_path = args.output
    else:
        base_name = os.path.splitext(input_path)[0]
        output_path = base_name + ".JCD"
        print(f"Auto-generated output file: {output_path}")

    post_date = args.post_date or infer_post_date(input_path)

    pay = pd.read_csv(input_path)

    required = ["Job_Number_Code","Regular Hours","OT Hours"] + MONEY_COLS
    missing = [c for c in required if c not in pay.columns]
    if missing:
        raise SystemExit(f"Missing expected columns: {missing}")

    pay["Regular Hours"] = pd.to_numeric(pay["Regular Hours"], errors="coerce").fillna(0.0)
    pay["OT Hours"] = pd.to_numeric(pay["OT Hours"], errors="coerce").fillna(0.0)
    for c in MONEY_COLS:
        pay[c] = clean_money(pay[c])

    job = pay.groupby("Job_Number_Code", dropna=False).agg({
        "Regular Hours":"sum",
        "OT Hours":"sum",
        "Reg Pay":"sum",
        "OT Pay":"sum",
        "Union_Fringe(TR1)":"sum",
        "Payroll Taxes":"sum",
        "Direct Insurance_JQ":"sum",
    }).reset_index().rename(columns={"Job_Number_Code":"Job"})

    job["Hours_Total"] = job["Regular Hours"] + job["OT Hours"]
    job["Wages_Total"] = job["Reg Pay"] + job["OT Pay"]

    rows = []
    def add(jobno, cost_type, units, amount):
        rows.append([
            "DC", jobno, "", cost_type, "", args.trans_type, post_date, post_date, "",
            fmt_012_2(units), "", fmt_012_2(amount), args.cost_code, args.gl, "", ""
        ])

    for _, r in job.iterrows():
        j = str(r["Job"]).strip()
        add(j, "LU", r["Hours_Total"], r["Wages_Total"])
        add(j, "LD", 0.0, r["Union_Fringe(TR1)"])
        add(j, "LT", 0.0, r["Payroll Taxes"])
        add(j, "LW", 0.0, r["Direct Insurance_JQ"])

    out = pd.DataFrame(rows)
    out.to_csv(output_path, index=False, header=False)

    print(f"Wrote {len(out)} lines to {output_path}")
    print(f"Posting/Transaction date: {post_date}")

if __name__ == "__main__":
    main()
