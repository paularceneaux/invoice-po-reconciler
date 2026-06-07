#!/usr/bin/env python3
"""Reconcile a supplier invoice against a purchase order, line by line.

The problem this comes from: a buyer builds a PO by applying list prices and a
stack of discounts (manufacturer rate, a specialty/contract rate, per-line
exceptions), then later has to check every incoming invoice line against what
the PO said it should cost. Done by hand at volume, this is hours a day of
careful, judgment-light arithmetic that still cannot be skipped, because one
wrong price slips straight into accounts payable.

This script does the arithmetic deterministically and flags only the lines that
disagree. There is no LLM here on purpose: pricing is a money decision you want
to be exact, repeatable, and auditable, so it lives in plain Python rules you
can read.

Pricing model (per line, in order):
    expected_unit = list_price
                    * (1 - manufacturer_discount)
                    * (1 - contract_discount)
    expected_unit = override_unit_price    # if a per-line exception applies
    expected_total = round(expected_unit * qty, 2)

Each invoice line is compared to its PO line. Differences inside a tolerance
(default $0.01 to absorb rounding) pass; anything larger is flagged with the
exact delta. Lines on the invoice with no matching PO line, or PO lines never
invoiced, are reported too.

This is a reference implementation against TOY data (`po.example.json`,
`invoice.example.json`). Swap in your own. Illustrative, not a turnkey AP system.

Usage:
    python reconcile.py --po po.example.json --invoice invoice.example.json
    python reconcile.py --po po.example.json --invoice invoice.example.json --tolerance 0.05
"""
from __future__ import annotations

import argparse
import json
import sys


def expected_unit_price(line: dict) -> float:
    """Compute the expected unit price for a PO line from list price + discounts,
    honoring a per-line override exception when present."""
    override = line.get("override_unit_price")
    if override is not None:
        return round(float(override), 4)

    price = float(line["list_price"])
    price *= (1.0 - float(line.get("manufacturer_discount", 0.0)))
    price *= (1.0 - float(line.get("contract_discount", 0.0)))
    return round(price, 4)


def build_po_index(po_lines: list[dict]) -> dict[str, dict]:
    """Index PO lines by sku, computing each line's expected unit and total."""
    index: dict[str, dict] = {}
    for line in po_lines:
        sku = str(line["sku"])
        unit = expected_unit_price(line)
        qty = float(line["qty"])
        index[sku] = {
            "sku": sku,
            "description": line.get("description", ""),
            "qty": qty,
            "expected_unit": unit,
            "expected_total": round(unit * qty, 2),
        }
    return index


def reconcile(po_lines: list[dict], invoice_lines: list[dict], tolerance: float) -> dict:
    """Compare invoice lines to PO lines. Returns a structured result with a
    clean/flagged verdict and the specific deltas."""
    po_index = build_po_index(po_lines)
    seen_skus: set[str] = set()
    line_results: list[dict] = []

    for inv in invoice_lines:
        sku = str(inv["sku"])
        seen_skus.add(sku)
        inv_unit = round(float(inv["unit_price"]), 4)
        inv_qty = float(inv["qty"])
        inv_total = round(inv_unit * inv_qty, 2)

        po = po_index.get(sku)
        if po is None:
            line_results.append({
                "sku": sku, "status": "no_po_line",
                "detail": "Invoice line has no matching PO line.",
                "invoice_total": inv_total,
            })
            continue

        issues = []
        if abs(inv_unit - po["expected_unit"]) > tolerance:
            issues.append({
                "field": "unit_price",
                "expected": po["expected_unit"],
                "invoiced": inv_unit,
                "delta": round(inv_unit - po["expected_unit"], 4),
            })
        if abs(inv_qty - po["qty"]) > tolerance:
            issues.append({
                "field": "qty",
                "expected": po["qty"],
                "invoiced": inv_qty,
                "delta": round(inv_qty - po["qty"], 4),
            })
        if abs(inv_total - po["expected_total"]) > tolerance:
            issues.append({
                "field": "line_total",
                "expected": po["expected_total"],
                "invoiced": inv_total,
                "delta": round(inv_total - po["expected_total"], 2),
            })

        line_results.append({
            "sku": sku,
            "description": po["description"],
            "status": "ok" if not issues else "mismatch",
            "issues": issues,
        })

    # PO lines that never appeared on the invoice.
    for sku, po in po_index.items():
        if sku not in seen_skus:
            line_results.append({
                "sku": sku, "status": "not_invoiced",
                "detail": "PO line was not found on the invoice.",
                "expected_total": po["expected_total"],
            })

    flagged = [r for r in line_results if r["status"] != "ok"]
    return {
        "verdict": "clean" if not flagged else "needs_review",
        "lines_checked": len(invoice_lines),
        "flagged_count": len(flagged),
        "lines": line_results,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--po", required=True, help="Purchase order JSON path")
    ap.add_argument("--invoice", required=True, help="Invoice JSON path")
    ap.add_argument("--tolerance", type=float, default=0.01,
                    help="Per-field tolerance to absorb rounding (default 0.01)")
    args = ap.parse_args()

    with open(args.po, encoding="utf-8") as fh:
        po_lines = json.load(fh)
    with open(args.invoice, encoding="utf-8") as fh:
        invoice_lines = json.load(fh)

    result = reconcile(po_lines, invoice_lines, args.tolerance)
    print(json.dumps(result, indent=2))
    if result["verdict"] != "clean":
        print(f"\n-> {result['flagged_count']} line(s) need a human's eyes before payment.",
              file=sys.stderr)
        return 0  # not a crash; a found discrepancy is the expected outcome
    print("\n-> All lines reconcile within tolerance.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
