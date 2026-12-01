"""Run the contract agent over every document from the command line.

From the code/ folder:
    .venv/bin/python -m agent                all files in ../documents, one agent
    .venv/bin/python -m agent --limit 5      just the first 5 (a cheap test run)
    .venv/bin/python -m agent --workers 4    four agents in parallel instead of eight

Writes out/report.md and out/customers.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import pipeline, report
from .config import DOCUMENTS_DIR, OUT_DIR, load_api_key


def print_event(kind: str, data: dict) -> None:
    if kind == "parsed":
        print(f"Parsed {data['total']} files")
    elif kind == "phase" and data["phase"] == "reading":
        print(f"Reading with {data['workers']} agents in parallel")
    elif kind == "file":
        found = ", ".join(f"{d['doc_type']} / {d['customer']}" for d in data["documents"])
        print(f"{data['index'] + 1:>3}. {data['file']}\n     -> {found or data['notes']}")
    elif kind == "phase" and data["phase"] == "grouping":
        print(f"\nGrouping {data['documents']} documents by customer...")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--documents", type=Path, default=DOCUMENTS_DIR)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--limit", type=int, help="only process the first N files")
    ap.add_argument("--workers", type=int, default=pipeline.DEFAULT_WORKERS,
                    help=f"agents running in parallel (default {pipeline.DEFAULT_WORKERS})")
    args = ap.parse_args()
    load_api_key()

    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    out = pipeline.run(args.documents.resolve(), out_dir / "cache", workers=args.workers,
                       limit=args.limit, on_event=print_event)

    (out_dir / "customers.json").write_text(json.dumps(out["customers"], indent=2))
    report.write_report(out["customers"], out["files"], out["documents"], out_dir / "report.md")
    print(f"{len(out['customers'])} customers, "
          f"{sum(len(c['contracts_in_order']) for c in out['customers'])} contracts ordered")
    print(f"Report: {out_dir / 'report.md'}")


if __name__ == "__main__":
    main()
