"""Make a copy of the UI page that calls a backend hosted somewhere else.

Usage: python web/build_site_page.py <backend_url> <output.html>
e.g.   python web/build_site_page.py https://hyphenate.onrender.com ../site/public/hyphenate/index.html
"""
import json
import sys
from pathlib import Path

PLACEHOLDER = 'window.CONTRACTS_API = "";'

if len(sys.argv) != 3:
    sys.exit(__doc__)
api, out = sys.argv[1].rstrip("/"), Path(sys.argv[2])
html = (Path(__file__).parent / "static" / "index.html").read_text()
if PLACEHOLDER not in html:
    sys.exit("Placeholder not found in index.html")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(html.replace(PLACEHOLDER, f"window.CONTRACTS_API = {json.dumps(api)};"))
print(f"Wrote {out} (API: {api})")
