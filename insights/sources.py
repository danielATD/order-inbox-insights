"""Read the three sources, either from fixtures/ (offline) or from the real APIs (live).

Live mode reads its settings from environment variables (see .env.example).
Tokens are only ever sent as headers and never written to disk or logs.
"""

import csv
import io
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def _get(url, headers=None, opener=urllib.request.urlopen):
    request = urllib.request.Request(url, headers=headers or {})
    with opener(request, timeout=30) as response:
        return response.read().decode("utf-8"), response.headers


def _need(name):
    value = os.environ.get(name, "")
    if not value:
        raise SystemExit(f"{name} is not set. Copy .env.example to .env, or run offline.")
    return value


def shopify(live=False, opener=urllib.request.urlopen):
    """Admin REST API, orders endpoint. Follows the Link header for pagination."""
    if not live:
        return json.loads((FIXTURES / "shopify_orders.json").read_text(encoding="utf-8"))
    store, token = _need("SHOPIFY_STORE"), _need("SHOPIFY_ADMIN_TOKEN")
    url = f"https://{store}/admin/api/2024-10/orders.json?status=any&limit=250"
    orders = []
    while url:
        text, headers = _get(url, {"X-Shopify-Access-Token": token}, opener)
        orders += json.loads(text)["orders"]
        url = next_link(headers.get("Link", ""))
    return {"orders": orders}


def next_link(header):
    for part in header.split(","):
        if 'rel="next"' in part:
            return part.split(";")[0].strip().strip("<>")
    return None


def sheet(live=False, opener=urllib.request.urlopen):
    """A Google Sheet published as CSV: the WhatsApp, phone and walk-in orders staff type in."""
    if live:
        text, _ = _get(_need("SHEET_CSV_URL"), opener=opener)
    else:
        text = (FIXTURES / "sheet_orders.csv").read_text(encoding="utf-8")
    return list(csv.DictReader(io.StringIO(text)))


def airtable(live=False, opener=urllib.request.urlopen):
    """Airtable REST API, list records. Follows the offset field for pagination."""
    if not live:
        return json.loads((FIXTURES / "airtable_inquiries.json").read_text(encoding="utf-8"))
    token, base = _need("AIRTABLE_TOKEN"), _need("AIRTABLE_BASE_ID")
    table = urllib.parse.quote(os.environ.get("AIRTABLE_TABLE", "Inquiries"))
    records, offset = [], None
    while True:
        url = f"https://api.airtable.com/v0/{base}/{table}?pageSize=100"
        if offset:
            url += "&offset=" + urllib.parse.quote(offset)
        text, _ = _get(url, {"Authorization": f"Bearer {token}"}, opener)
        page = json.loads(text)
        records += page["records"]
        offset = page.get("offset")
        if not offset:
            return {"records": records}
