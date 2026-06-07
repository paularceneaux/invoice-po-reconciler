# Invoice / PO Reconciler

A small, deterministic engine that checks a supplier invoice against a purchase
order line by line, applies the same discount stack a buyer applies by hand, and
flags only the lines that disagree.

The problem it comes from: building a PO means starting at list price and
layering discounts (a manufacturer rate, a contract or specialty rate, the odd
per-line exception), and then every incoming invoice has to be checked back
against that math before it gets paid. At volume that is hours a day of careful
arithmetic that cannot be skipped, because one wrong unit price flows straight
into accounts payable.

There is deliberately **no LLM here**. Pricing is a money decision you want exact,
repeatable, and auditable, so it stays in plain Python rules you can read.

## The pricing model

Per line, in order:

```
expected_unit = list_price
              * (1 - manufacturer_discount)
              * (1 - contract_discount)

expected_unit = override_unit_price        # if a per-line exception applies

expected_total = round(expected_unit * qty, 2)
```

Each invoice line is compared to its PO line. Anything inside a tolerance
(default $0.01, to absorb rounding) passes; anything larger is flagged with the
exact delta. Invoice lines with no matching PO line, and PO lines that were never
invoiced, are reported too.

## What it shows

- **Deterministic, auditable pricing** — discount stacking and per-line
  overrides in code you can read, not a black box
- **Exact discrepancy reporting** — every flag carries expected vs invoiced and
  the delta, so a human knows precisely what to check
- **Full coverage** — catches overcharges, quantity mismatches, surprise line
  items, and missing lines, not just price-per-unit
- **A clean verdict** — `clean` or `needs_review`, so it drops into a workflow

## Quick start

Runs fully offline, no dependencies beyond the standard library:

```bash
python reconcile.py --po po.example.json --invoice invoice.example.json
```

The included example invoice is built to trip several cases at once: one correct
line, one overcharged line, one correctly contract-priced override, one invoice
line with no PO, and one PO line that never got invoiced.

```json
{
  "verdict": "needs_review",
  "lines_checked": 4,
  "flagged_count": 3,
  "lines": [
    { "sku": "SKU-1001", "status": "ok", "issues": [] },
    {
      "sku": "SKU-1002",
      "status": "mismatch",
      "issues": [
        { "field": "unit_price", "expected": 225.0, "invoiced": 230.0, "delta": 5.0 }
      ]
    }
  ]
}
```

Loosen the match with `--tolerance 0.05` if your data carries more rounding.

## Adapting it

The PO and invoice schemas are simple JSON arrays (`*.example.json`). Add
discount tiers or exception rules in `expected_unit_price()`; the comparison and
reporting structure stays the same. This is an illustration of the reconciliation
pattern, not a production AP system.

## License

MIT — see [LICENSE](LICENSE).
