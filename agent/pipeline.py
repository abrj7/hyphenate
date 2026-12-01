"""The whole run, reusable from the command line and the web UI.

parse every file -> agent reads each file -> agent groups by customer ->
code orders each customer's contracts.
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

import anthropic

from . import report
from .config import CODE_DIR
from .contract_agent import ContractAgent

sys.path.insert(0, str(CODE_DIR))  # so the parser in code/extract.py can be imported
from extract import extract_all  # noqa: E402

Event = Callable[[str, dict], None]

# Agents reading files at the same time. Each is an independent request on the
# same API key; the SDK backs off and retries if the account's rate limit is hit.
DEFAULT_WORKERS = 8


def run(documents_dir: Path, cache_dir: Path, *, workers: int = DEFAULT_WORKERS,
        limit: Optional[int] = None, on_event: Optional[Event] = None) -> dict:
    emit = on_event or (lambda kind, data: None)

    # 1. Parse every file to text (local and fast).
    emit("phase", {"phase": "parsing"})
    records = []
    for record in extract_all(documents_dir):
        if limit and len(records) >= limit:
            break
        records.append(record)
    emit("parsed", {"total": len(records)})

    # 2. Several agents read files in parallel, one file per request.
    workers = max(1, min(workers, len(records) or 1))
    emit("phase", {"phase": "reading", "workers": workers})
    agent = ContractAgent(documents_dir, cache_dir)
    file_results: list[Optional[dict]] = [None] * len(records)

    def read(i: int) -> None:
        try:
            result = agent.read_file(records[i])
        except anthropic.AuthenticationError:
            raise  # a bad key fails every file; stop the whole run
        except anthropic.APIError as e:  # retries exhausted: skip this file, keep the rest going
            result = agent._unreadable(records[i], f"API error after retries, not saved; re-run to retry: {e}")
        file_results[i] = result
        emit("file", {"index": i, "file": records[i]["file"], "readable": result["readable"],
                      "notes": result.get("notes"), "cached": result.get("_cached", False),
                      "documents": [{"doc_type": d["doc_type"], "customer": d["customer_legal_name"],
                                     "is_contract": d["is_contract"]} for d in result["documents"]]})

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(read, range(len(records))))

    # 3. Group by customer, then order each customer's contracts in code.
    docs, files = report.flatten(file_results, records)
    emit("phase", {"phase": "grouping", "documents": len(docs)})
    customers = report.validate(agent.group_customers(docs), docs)
    result = report.build(customers, docs)
    return {"customers": result, "files": files, "documents": docs}
