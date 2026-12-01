# Hyphenate: contract repository analyzer

Upload a folder of customer files (PDF, Word, Excel). For every file it reports the customer, whether it is a contract, and each customer's contracts in order.

Live demo: https://abdullahr.com/hyphenate (needs an access code)

## How it works

1. **Parse locally.** `extract.py` turns every file into page-by-page text (pypdf, python-docx, openpyxl). 109 files take about 3 seconds. Scanned PDFs with no text layer are flagged.
2. **Agents read files in parallel.** Each file is one Claude request returning structured JSON (`agent/schemas.py`): customer legal name, contract or not, document type and number, the agreements it references, effective and signature dates, signed/draft status, and any mismatch between the filename and the content. Eight run at once on one API key. Scans are sent as the PDF itself so Claude reads the page images.
3. **Group customers.** One more call groups documents by legal entity, using the agreement numbers they cite to link spelling variants.
4. **Order in code.** Contracts are sorted by effective date, then document type (MSA, order form, SOW, amendment, renewal), then amendment number. Sorting is deterministic, so the same input always gives the same order.

Design choices:
- **Facts come from the content, not the filename.** In the sample data, "Amendment 1" was actually the Second Amendment, and one customer's SOW sat in another customer's folder.
- **Sending text instead of PDFs uses about 3x fewer input tokens.** A PDF is billed as page images plus text.
- **Answers are cached by file hash**, so re-uploads only pay for new files.

## Run locally

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
echo "ANTHROPIC_API_KEY=sk-ant-..." > env/.env
.venv/bin/python -m web.server          # UI at http://localhost:3000
.venv/bin/python -m agent --limit 5     # or the command line
```

## Deploy

`render.yaml` deploys the API to Render. Set `ANTHROPIC_API_KEY` and `ACCESS_CODE` as secrets there. `web/build_site_page.py` makes a copy of the UI that points at the deployed API, for hosting on a static site.
