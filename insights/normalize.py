"""Turn each source's own format into one shape: orders and inquiries.

Every rule here exists because a row in the fixtures broke without it. Rows that
cannot be trusted are not guessed: they are dropped and counted with a reason, so
the quality report says exactly what was left out.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

PANAMA = timezone(timedelta(hours=-5))  # no daylight saving time

CHANNELS = {
    "whatsapp": "WhatsApp",
    "wa": "WhatsApp",
    "llamada": "Phone",
    "telefono": "Phone",
    "phone": "Phone",
    "tienda": "Walk-in",
    "local": "Walk-in",
    "web form": "Web form",
    "instagram": "Instagram",
    "instagram dm": "Instagram",
}


@dataclass
class Order:
    source: str  # shopify | sheet
    source_id: str
    channel: str  # Online store | WhatsApp | Phone | Walk-in
    created_at: datetime  # Panama time
    customer_name: str
    phone: str | None  # E.164, +507XXXXXXXX
    email: str | None
    total: float
    paid: bool
    items: list = field(default_factory=list)  # [(product, quantity, line_total)]


@dataclass
class Inquiry:
    source_id: str
    channel: str
    created_at: datetime
    customer_name: str
    phone: str | None
    email: str | None
    message: str
    replied_at: datetime | None


@dataclass
class Quality:
    rows_in: dict = field(default_factory=dict)
    dropped: list = field(default_factory=list)  # (source, id, reason)
    duplicates: list = field(default_factory=list)  # (source, id, kept_id)
    fixed: dict = field(default_factory=dict)  # what had to be rewritten, by kind

    def note(self, kind):
        self.fixed[kind] = self.fixed.get(kind, 0) + 1


def phone(raw, quality=None):
    """Panama mobile numbers to +507XXXXXXXX. Anything else is None."""
    if not raw:
        return None
    digits = re.sub(r"\D", "", str(raw))
    if len(digits) == 11 and digits.startswith("507"):
        digits = digits[3:]
    if len(digits) == 8 and digits.startswith("6"):
        result = "+507" + digits
        if quality is not None and str(raw).strip() != result:
            quality.note("phone reformatted")
        return result
    return None


def email(raw):
    if not raw or "@" not in str(raw):
        return None
    return str(raw).strip().lower()


def contact(raw, quality=None):
    """A free text 'contact' field holds either an email or a phone."""
    return (None, email(raw)) if raw and "@" in str(raw) else (phone(raw, quality), None)


def money(raw, quality=None):
    """'B/. 12.50', '$12.50', '12,50' and '12.5' are all 12.5. The balboa is pegged 1:1 to the dollar."""
    text = str(raw).strip()
    cleaned = re.sub(r"(?i)b/\.?|\$|usd|\s", "", text)
    if re.fullmatch(r"\d+,\d{1,2}", cleaned):
        cleaned = cleaned.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", cleaned):
        cleaned = cleaned.replace(",", "")
    try:
        value = round(float(cleaned), 2)
    except ValueError:
        raise ValueError(f"not an amount: {raw!r}") from None
    if quality is not None and cleaned != text:
        quality.note("amount cleaned")
    return value


def sheet_date(raw):
    """Staff type dates three ways. Day first, always (Panama)."""
    text = str(raw).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%y", "%Y-%m-%d", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).replace(hour=12, tzinfo=PANAMA)
        except ValueError:
            continue
    raise ValueError(f"not a date: {raw!r}")


def iso(raw):
    return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone(PANAMA)


def channel(raw):
    key = strip_accents(str(raw)).strip().lower()
    return CHANNELS.get(key, "Other")


def strip_accents(text):
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def from_shopify(payload, quality):
    orders = []
    quality.rows_in["shopify"] = len(payload["orders"])
    for o in payload["orders"]:
        if o.get("cancelled_at"):
            quality.dropped.append(("shopify", o["name"], "cancelled order"))
            continue
        c = o.get("customer") or {}
        orders.append(
            Order(
                source="shopify",
                source_id=str(o["name"]),
                channel="Online store",
                created_at=iso(o["created_at"]),
                customer_name=f"{c.get('first_name', '')} {c.get('last_name', '')}".strip(),
                phone=phone(c.get("phone"), quality),
                email=email(c.get("email")),
                total=money(o["total_price"]),
                paid=o.get("financial_status") == "paid",
                items=[
                    (li["title"], int(li["quantity"]), round(int(li["quantity"]) * float(li["price"]), 2))
                    for li in o.get("line_items", [])
                ],
            )
        )
    return orders


def from_sheet(rows, quality):
    orders, seen = [], {}
    quality.rows_in["sheet"] = len(rows)
    for n, r in enumerate(rows, start=2):  # row 1 is the header in the sheet
        row_id = f"row {n}"
        try:
            created = sheet_date(r["fecha"])
            total = money(r["total"], quality)
        except ValueError as err:
            quality.dropped.append(("sheet", row_id, str(err)))
            continue
        tel = phone(r["telefono"], quality)
        if tel is None:
            quality.dropped.append(("sheet", row_id, "no valid phone, cannot tie the order to a customer"))
            continue
        key = (created.date(), tel, r["producto"].strip(), int(r["cantidad"]), total)
        if key in seen:
            quality.duplicates.append(("sheet", row_id, seen[key]))
            continue
        seen[key] = row_id
        status = r["estado"].strip().lower()
        if status != r["estado"]:
            quality.note("status trimmed or lowercased")
        orders.append(
            Order(
                source="sheet",
                source_id=row_id,
                channel=channel(r["canal"]),
                created_at=created,
                customer_name=r["cliente"].strip(),
                phone=tel,
                email=None,
                total=total,
                paid=status == "pagado",
                items=[(r["producto"].strip(), int(r["cantidad"]), total)],
            )
        )
    return orders


def from_airtable(payload, quality):
    out = []
    quality.rows_in["airtable"] = len(payload["records"])
    for rec in payload["records"]:
        f = rec["fields"]
        tel, mail = contact(f.get("Contact"), quality)
        if not (tel or mail):
            quality.dropped.append(("airtable", rec["id"], "no usable phone or email"))
            continue
        out.append(
            Inquiry(
                source_id=rec["id"],
                channel=channel(f.get("Source", "")),
                created_at=iso(rec["createdTime"]),
                customer_name=f.get("Name", "").strip(),
                phone=tel,
                email=mail,
                message=f.get("Message", "").strip(),
                replied_at=iso(f["Replied at"]) if f.get("Replied at") else None,
            )
        )
    return out
