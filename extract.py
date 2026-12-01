"""Stage 1: walk an upload folder and turn every file into text.

Output: one JSON record per file in <out>/extracted.jsonl with the path the
user uploaded it under, its text (per page for PDFs), and flags the AI stage
needs (e.g. `needs_vision` for scanned PDFs with no text layer).

Usage: python extract.py <upload_dir> <out_dir>
"""
from __future__ import annotations

import hashlib
import json
import logging
import sys
from pathlib import Path

import docx
import openpyxl
from pypdf import PdfReader

# Broken files are recorded with status="error"; pypdf's own warnings are just noise.
logging.getLogger("pypdf").setLevel(logging.ERROR)

SKIP_NAMES ={".DS_Store", "Thumbs.db", "manifest.csv"}
SKIP_DIRS = {"__MACOSX", "code", ".git"}
# A PDF page with fewer characters than this is treated as having no text layer.
MIN_CHARS_PER_PAGE = 40


def extract_pdf(path: Path) -> dict:
    reader = PdfReader(path)
    pages = [(p.extract_text() or "").strip() for p in reader.pages]
    text_chars = sum(len(p) for p in pages)
    return {
        "pages": pages,
        "page_count": len(pages),
        # Scanned PDFs (photos, scanner output) have no text layer; the AI stage
        # sends the PDF itself so Claude reads the page images.
        "needs_vision": text_chars < MIN_CHARS_PER_PAGE * max(len(pages), 1),
    }


def extract_docx(path: Path) -> dict:
    d = docx.Document(path)
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for table in d.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            parts.append(" | ".join(cells))
    return {"pages": ["\n".join(parts)], "page_count": 1, "needs_vision": False}


def extract_xlsx(path: Path) -> dict:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    sheets = []
    for ws in wb.worksheets:
        rows = []
        for row in ws.iter_rows(values_only=True):
            if any(v is not None for v in row):
                rows.append(" | ".join("" if v is None else str(v) for v in row))
        sheets.append(f"[Sheet: {ws.title}]\n" + "\n".join(rows))
    return {"pages": sheets, "page_count": len(sheets), "needs_vision": False}


EXTRACTORS = {".pdf": extract_pdf, ".docx": extract_docx, ".xlsx": extract_xlsx}


def iter_files(root: Path):
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name in SKIP_NAMES:
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        yield path


def extract_file(path: Path, root: Path, seen_hashes: dict[str, str]) -> dict:
    """Parse one file into a record. `seen_hashes` is shared across calls to spot copies."""
    rel = str(path.relative_to(root))
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    record = {
        "file": rel,
        "sha256": sha,
        # Byte-identical copies are flagged here; near-duplicates
        # (signed vs unsigned) are left for the agent.
        "duplicate_of": seen_hashes.get(sha),
    }
    seen_hashes.setdefault(sha, rel)
    extractor = EXTRACTORS.get(path.suffix.lower())
    if extractor is None:
        record.update(status="unsupported", pages=[], page_count=0, needs_vision=False)
    else:
        try:
            record.update(status="ok", **extractor(path))
        except Exception as e:  # corrupt / encrypted files shouldn't stop the run
            record.update(status="error", error=repr(e), pages=[], page_count=0, needs_vision=False)
    return record


def extract_all(root: Path):
    """Yield a parsed record for every document under `root`."""
    seen_hashes: dict[str, str] = {}
    for path in iter_files(root):
        yield extract_file(path, root, seen_hashes)


def main(root: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "extracted.jsonl"
    n = 0
    with out_path.open("w") as out:
        for record in extract_all(root):
            rel = record["file"]
            out.write(json.dumps(record) + "\n")
            n += 1
            flag = " [needs vision]" if record.get("needs_vision") else ""
            print(f"{record['status']:11} {record['page_count']:>3}p  {rel}{flag}")
    print(f"\n{n} files -> {out_path}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
