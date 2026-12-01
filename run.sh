#!/bin/sh
# Run the contract agent over ../documents. Put your API key in env/.env first.
#   ./run.sh                          all files
#   ./run.sh --limit 5                first 5 files (cheap test)
#   ./run.sh --collect <folder>       first copy new uploads from <folder> into ../documents
set -e
cd "$(dirname "$0")"
if [ "$1" = "--collect" ]; then .venv/bin/python -I collect.py "$2" ../documents; shift 2; fi
.venv/bin/python -m agent "$@"
