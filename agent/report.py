"""Turn the agent's answers into per-customer contract timelines and a report.

Ordering is plain code, so it is reproducible: effective date, then document
type, then amendment number.
"""
from __future__ import annotations

from pathlib import Path

from .schemas import Customer, Grouping

# Same-day tie-break: the governing agreement comes before what hangs off it.
TYPE_RANK = {"nda": 0, "msa": 1, "enterprise_agreement": 1, "order_form": 2, "sow": 3,
             "amendment": 4, "renewal_order_form": 5, "other_agreement": 6}


def flatten(file_results: list[dict], records: list[dict]) -> tuple[list[dict], list[dict]]:
    """One row per document (a file can hold several) and one row per file."""
    dup_of = {r["file"]: r["duplicate_of"] for r in records}
    docs, files = [], []
    for res in file_results:
        dup = dup_of.get(res["file"])
        files.append({"file": res["file"], "readable": res["readable"], "notes": res.get("notes"),
                      "duplicate_of": dup})
        for i, d in enumerate(res["documents"], 1):
            docs.append({"id": f"{res['file']}#{i}", "file": res["file"], "duplicate_of": dup, **d})
    return docs, files


def validate(grouping: Grouping, docs: list[dict]) -> list[Customer]:
    """Every document must land in exactly one place; repair rather than drop."""
    by_id = {d["id"]: d for d in docs}
    seen: set[str] = set()
    customers = []
    for c in grouping.customers:
        ids = [i for i in c.document_ids if i in by_id and i not in seen]
        seen.update(ids)
        if ids:
            customers.append(c.model_copy(update={"document_ids": ids}))
    seen.update(i for i in grouping.no_customer if i in by_id)
    for d in docs:  # anything the agent skipped becomes its own customer, by stated name
        if d["id"] not in seen and d["customer_legal_name"]:
            customers.append(Customer(canonical_name=d["customer_legal_name"], aliases=[],
                                      document_ids=[d["id"]], reasoning="Not grouped by the agent; kept as stated."))
    return customers


def sort_key(d: dict):
    date = d["effective_date"] or d["execution_date"] or "9999-12-31"
    return (date, TYPE_RANK.get(d["doc_type"], 9), d["amendment_number"] or 0, d["id"])


def build(customers: list[Customer], docs: list[dict]) -> list[dict]:
    by_id = {d["id"]: d for d in docs}
    out = []
    for c in sorted(customers, key=lambda c: c.canonical_name.lower()):
        members = [by_id[i] for i in c.document_ids]
        contracts = sorted((d for d in members if d["is_contract"] and not d["duplicate_of"]), key=sort_key)
        out.append({
            "customer": c.canonical_name,
            "aliases": c.aliases,
            "grouping_reasoning": c.reasoning,
            "contracts_in_order": [{"seq": n, **d} for n, d in enumerate(contracts, 1)],
            "duplicates": [d for d in members if d["duplicate_of"]],
            "non_contracts": [d for d in members if not d["is_contract"] and not d["duplicate_of"]],
        })
    return out


def _esc(s) -> str:
    return "" if s is None else str(s).replace("|", "\\|")


def write_report(result: list[dict], files: list[dict], docs: list[dict], path: Path) -> None:
    by_file: dict[str, list[dict]] = {}
    for d in docs:
        by_file.setdefault(d["file"], []).append(d)
    customer_of = {d["id"]: c["customer"] for c in result
                   for d in c["contracts_in_order"] + c["duplicates"] + c["non_contracts"]}

    lines = ["# Contract repository report", "", "## Contracts by customer, in order", ""]
    for c in result:
        lines += [f"### {c['customer']}", ""]
        if c["aliases"]:
            lines += [f"Also seen as: {', '.join(c['aliases'])}", ""]
        if c["contracts_in_order"]:
            lines += ["| # | Effective | Type | Title | No. | Status | File |", "|---|---|---|---|---|---|---|"]
            for d in c["contracts_in_order"]:
                lines.append("| " + " | ".join(_esc(x) for x in (
                    d["seq"], d["effective_date"] or "?", d["doc_type"], d["title"],
                    d["document_number"], d["execution_status"], d["file"])) + " |")
        else:
            lines.append("No contracts found.")
        if c["non_contracts"]:
            lines += ["", "Other files: " + "; ".join(f"{d['file']} ({d['doc_type']})" for d in c["non_contracts"])]
        lines.append("")

    lines += ["## Every uploaded file", "", "| File | Customer | Contract? | Type |", "|---|---|---|---|"]
    for f in files:
        if not f["readable"]:
            lines.append(f"| {_esc(f['file'])} | - | unreadable | {_esc(f['notes'])} |")
            continue
        for d in by_file.get(f["file"], []):
            many = len(by_file[f["file"]]) > 1
            lines.append("| " + " | ".join(_esc(x) for x in (
                f["file"] + (f" (p. {d['pages']})" if many else ""),
                customer_of.get(d["id"], "-"), "yes" if d["is_contract"] else "no", d["doc_type"])) + " |")

    flags = [(d["file"], d["filename_mismatch"]) for d in docs if d["filename_mismatch"]]
    flags += [(f["file"], f"duplicate of {f['duplicate_of']}") for f in files if f["duplicate_of"]]
    flags += [(d["file"], f"{d['title']} is {d['execution_status']}") for d in docs
              if d["is_contract"] and d["execution_status"] in ("draft", "unsigned", "partially_signed")]
    if flags:
        lines += ["", "## Needs a human look", ""] + [f"- **{_esc(f)}**: {_esc(m)}" for f, m in flags]
    path.write_text("\n".join(lines) + "\n")
