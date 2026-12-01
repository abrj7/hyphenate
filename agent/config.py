"""Paths, model and API key loading for the contract agent."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

CODE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = CODE_DIR / "env" / ".env"
DOCUMENTS_DIR = CODE_DIR.parent / "documents"
OUT_DIR = Path(os.environ.get("CONTRACT_OUT_DIR", CODE_DIR / "out"))

MODEL = "claude-opus-5-5"


def load_api_key() -> None:
    """Load ANTHROPIC_API_KEY from code/env/.env; stop with a clear message if it's missing."""
    load_dotenv(ENV_FILE)
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        sys.exit(f"No API key found. Paste it into {ENV_FILE} as ANTHROPIC_API_KEY=sk-ant-...")
