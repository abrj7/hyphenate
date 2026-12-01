"""The contract agent: reads one parsed file at a time, then groups customers.

Each file gets its own request, so one 160-page contract never crowds out the
next. Answers are cached by file hash in out/cache/, so a re-run (or a run
that stopped halfway) only pays for files not yet read.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import anthropic

from . import prompts
from .config import MODEL
from .schemas import FileAnalysis, Grouping

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ContractAgent:
    def __init__(self, documents_dir: Path, cache_dir: Path):
        # Generous retries: with many agents in parallel, brief rate limiting is expected
        # and the SDK waits out each 429 using the server's retry-after.
        self.client = anthropic.Anthropic(max_retries=10)
        self.documents_dir = documents_dir
        self.cache_dir = cache_dir
        cache_dir.mkdir(parents=True, exist_ok=True)

    # ---- job 1: read one file ------------------------------------------------

    def read_file(self, record: dict) -> dict:
        """Take a parsed record from extract.py and return what the file contains."""
        cache_path = self.cache_dir / f"{record['sha256']}.json"
        if cache_path.exists():
            cached = json.loads(cache_path.read_text())
            cached["file"] = record["file"]  # same bytes may be uploaded under another name
            cached["_cached"] = True
            return cached

        if record["status"] == "unsupported":
            return self._unreadable(record, "Unsupported file type.")
        if (self.documents_dir / record["file"]).stat().st_size == 0:
            return self._unreadable(record, "File is empty (0 bytes).")

        try:
            response = self.client.beta.messages.parse(
                model=MODEL,
                max_tokens=16000,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                output_config={"effort": "medium"},
                system=prompts.READ_FILE,
                messages=[{"role": "user", "content": self._file_content(record)}],
                output_format=FileAnalysis,
            )
        except anthropic.BadRequestError as e:  # e.g. a truncated PDF the API cannot open
            return self._unreadable(record, f"API rejected the file: {e.message}")

        if response.stop_reason == "refusal":
            return self._unreadable(record, "Model declined to process this file.")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            return self._unreadable(record, f"No complete answer (stop_reason={response.stop_reason}).")

        result = {"file": record["file"], "sha256": record["sha256"], "model": response.model,
                  **response.parsed_output.model_dump(mode="json")}
        cache_path.write_text(json.dumps(result, indent=2))
        return result

    def _file_content(self, record: dict) -> list[dict]:
        header = f"File name: {record['file']}"
        is_pdf = record["file"].lower().endswith(".pdf")
        if is_pdf and (record["needs_vision"] or record["status"] == "error"):
            # Scans and PDFs our parser couldn't open: let Claude read the pages directly.
            data = base64.standard_b64encode((self.documents_dir / record["file"]).read_bytes()).decode()
            return [
                {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}},
                {"type": "text", "text": f"{header}\nThis PDF has no usable text layer, so it is attached directly. Read the page images."},
            ]
        body = "\n\n".join(f"=== Page {i} ===\n{p}" for i, p in enumerate(record["pages"], 1))
        return [{"type": "text", "text": f"{header}\n\n<document>\n{body}\n</document>"}]

    @staticmethod
    def _unreadable(record: dict, reason: str) -> dict:
        return {"file": record["file"], "sha256": record["sha256"], "readable": False,
                "documents": [], "notes": reason, "error": True}

    # ---- job 2: group documents by customer ------------------------------------

    def group_customers(self, docs: list[dict]) -> Grouping:
        rows = [{k: d[k] for k in ("id", "customer_legal_name", "doc_type", "document_number",
                                   "references", "effective_date", "entity_note")} for d in docs]
        # Streamed because the answer lists every document ID and can be long.
        with self.client.beta.messages.stream(
            model=MODEL,
            max_tokens=64000,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            output_config={"effort": "high"},
            system=prompts.GROUP_CUSTOMERS,
            messages=[{"role": "user", "content": "<documents>\n" + json.dumps(rows, indent=1) + "\n</documents>"}],
            output_format=Grouping,
        ) as stream:
            response = stream.get_final_message()
        if response.stop_reason in ("refusal", "max_tokens") or response.parsed_output is None:
            raise RuntimeError(f"Customer grouping failed (stop_reason={response.stop_reason}).")
        return response.parsed_output
