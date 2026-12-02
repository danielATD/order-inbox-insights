"""Label each customer question with a category and whether it is a sales lead.

Two backends with the same output:
- offline: keyword rules in Spanish. Used by the tests and CI, no key needed.
- claude: the Anthropic Messages API over plain HTTPS (urllib, no SDK).

The model's answer is never trusted as is: it must be JSON, the category must be
one of CATEGORIES and is_lead must be a boolean. Anything else falls back to the
offline rules and is counted, so a bad answer cannot put a made-up category on the
dashboard.
"""

import json
import os
import re
import urllib.request

from .normalize import strip_accents

CATEGORIES = ["custom_order", "pricing", "delivery", "complaint", "hours_location", "other"]

RULES = [
    ("complaint", r"tarde|aplastad|cobraron dos|mal estado|queja|reclamo"),
    ("custom_order", r"personalizad|boda|evento|cumplea|cotizar|para \d+ personas|\d+ empanadas"),
    ("delivery", r"entrega|delivery|llegan a|envio"),
    ("pricing", r"cuanto cuesta|precio|cuanto cobran|vale la"),
    ("hours_location", r"hora|abren|donde queda|direccion|mapa"),
]
LEAD = r"cotizar|precio|cuanto cuesta|personalizad|evento|boda|cumplea|necesito \d+"

PROMPT = """You label messages that customers send to a small bakery in Panama City.
Messages are usually in Spanish. Reply with JSON only, no other text:
{"category": one of %s, "is_lead": true if the person wants to buy or asks for a quote, else false}

Message:
%s"""


def offline(message):
    text = strip_accents(message.lower())
    category = next((c for c, pattern in RULES if re.search(pattern, text)), "other")
    return {"category": category, "is_lead": bool(re.search(LEAD, text)), "by": "rules"}


def validate(raw):
    """Return the parsed label or None if the model broke the contract."""
    match = re.search(r"\{.*\}", raw, flags=re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if data.get("category") not in CATEGORIES or not isinstance(data.get("is_lead"), bool):
        return None
    return {"category": data["category"], "is_lead": data["is_lead"], "by": "claude"}


def ask_claude(message, api_key, model, opener=urllib.request.urlopen):
    body = json.dumps(
        {
            "model": model,
            "max_tokens": 100,
            "temperature": 0,
            "messages": [{"role": "user", "content": PROMPT % (CATEGORIES, message)}],
        }
    ).encode()
    request = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        method="POST",
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
    )
    with opener(request, timeout=30) as response:
        payload = json.load(response)
    return "".join(block.get("text", "") for block in payload.get("content", []))


def classify_all(inquiries, use_claude=False, opener=urllib.request.urlopen):
    """Return {source_id: label} and a small report of what happened."""
    labels, report = {}, {"backend": "claude" if use_claude else "rules", "fallbacks": 0}
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    model = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-4-5")
    if use_claude and not api_key:
        raise SystemExit("ANTHROPIC_API_KEY is not set. Put it in .env or run without --claude.")
    for inquiry in inquiries:
        label = None
        if use_claude:
            try:
                label = validate(ask_claude(inquiry.message, api_key, model, opener))
            except OSError:
                label = None
            if label is None:
                report["fallbacks"] += 1
        labels[inquiry.source_id] = label or offline(inquiry.message)
    return labels, report
