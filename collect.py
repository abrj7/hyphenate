"""Stage 0: copy every uploaded document into one flat folder.

Originals are left untouched. Each copy's name carries its original folder,
e.g. 'Acme/Amendment 1 - add seats.pdf' -> 'Acme__Amendment 1 - add seats.pdf',
so names don't collide and the uploader's folder stays visible as a hint.
A manifest.csv maps every copy back to its original path.

Usage: python collect.py <source_dir> <documents_dir>
"""
from __future__ import annotations

import csv
import shutil
import sys
from pathlib import Path

DOC_EXTS = {".pdf", ".docx", ".xlsx"}
SKIP_DIRS = {"__MACOSX", "code", "documents", ".git"}


def main(src: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    manifest = dest / "manifest.csv"
    # Keep earlier entries: their originals may no longer exist.
    rows = [tuple(r) for r in list(csv.reader(manifest.open()))[1:]] if manifest.exists() else []
    known = {r[0] for r in rows}
    copied = 0
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src)
        if not path.is_file() or path.suffix.lower() not in DOC_EXTS:
            continue
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        flat = "__".join(rel.parts)
        shutil.copy2(path, dest / flat)
        copied += 1
        if flat not in known:
            rows.append((flat, str(rel)))
            known.add(flat)
    with manifest.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["file", "original_path"])
        w.writerows(rows)
    print(f"Copied {copied} files to {dest} ({len(rows)} in manifest)")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
