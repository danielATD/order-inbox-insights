"""Generate the synthetic fixtures in fixtures/ (deterministic, seed 7).

The business is made up: a small bakery in Panama City that sells through a
Shopify store, takes WhatsApp and phone orders that staff type into a Google
Sheet, and gets questions through a web form and Instagram that land in Airtable.
The mess is on purpose: it is the kind of data a small business really has.

Run:  python scripts/make_fixtures.py
"""

import csv
import json
import random
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
PANAMA = timezone(timedelta(hours=-5))
rng = random.Random(7)

FIRST = [
    "Ana",
    "Luis",
    "María",
    "Carlos",
    "Sofía",
    "Jorge",
    "Valeria",
    "Diego",
    "Lucía",
    "Andrés",
    "Gabriela",
    "Ricardo",
    "Isabel",
    "Fernando",
    "Camila",
    "Héctor",
    "Daniela",
    "Raúl",
    "Paola",
    "Iván",
]
LAST = ["González", "Rodríguez", "Pérez", "Castillo", "Herrera", "Vargas", "Sánchez", "Batista", "Ríos", "Mendoza"]
PRODUCTS = [
    ("Pan de masa madre", 6.50),
    ("Croissant de mantequilla", 2.75),
    ("Torta de chocolate (entera)", 32.00),
    ("Caja de 6 empanadas", 9.00),
    ("Galletas de avena (docena)", 7.50),
    ("Pie de limón", 18.00),
]

customers = []
for i in range(36):
    first, last = rng.choice(FIRST), rng.choice(LAST)
    phone = f"6{rng.randint(100, 999)}{rng.randint(1000, 9999)}"
    email = f"{first.lower()[:3]}{last.lower()[:4]}{i}@example.com".encode("ascii", "ignore").decode()
    customers.append({"first": first, "last": last, "phone": phone, "email": email})


def messy_phone(p):
    styles = [p, f"{p[:4]}-{p[4:]}", f"+507 {p[:4]} {p[4:]}", f"507{p}", f"({p[:4]}) {p[4:]}", f"+507-{p}"]
    return rng.choice(styles)


def when(day):
    return datetime(2026, 11, day, rng.randint(7, 19), rng.choice([0, 10, 25, 40, 55]), tzinfo=PANAMA)


def shopify():
    orders = []
    for n in range(48):
        c = rng.choice(customers[:24])
        items = rng.sample(PRODUCTS, rng.randint(1, 3))
        lines = [{"title": t, "quantity": rng.randint(1, 3), "price": f"{p:.2f}"} for t, p in items]
        total = sum(int(li["quantity"]) * float(li["price"]) for li in lines)
        created = when(rng.randint(1, 30))
        orders.append(
            {
                "id": 5100000000 + n,
                "name": f"#{1001 + n}",
                "created_at": created.isoformat(),
                "total_price": f"{total:.2f}",
                "currency": "USD",
                "financial_status": rng.choice(["paid"] * 9 + ["pending"]),
                "cancelled_at": None if n % 17 else created.isoformat(),
                "customer": {
                    "first_name": c["first"],
                    "last_name": c["last"],
                    "email": c["email"].upper() if n % 5 == 0 else c["email"],
                    "phone": messy_phone(c["phone"]) if n % 3 else None,
                },
                "line_items": lines,
            }
        )
    orders.sort(key=lambda o: o["created_at"])
    return {"orders": orders}


def sheet():
    rows = []
    channels = ["WhatsApp", "whatsapp", "WA", "Llamada", "llamada ", "Tienda", "tienda"]
    for _ in range(40):
        c = rng.choice(customers[12:])
        title, price = rng.choice(PRODUCTS)
        qty = rng.randint(1, 4)
        total = qty * price
        d = when(rng.randint(1, 30))
        fmt = rng.choice(["{:%d/%m/%Y}", "{:%d-%m-%y}", "{:%Y-%m-%d}"])
        money = rng.choice([f"B/. {total:.2f}", f"{total:.2f}", f"${total:.2f}", f"{total:.2f}".replace(".", ",")])
        rows.append(
            {
                "fecha": fmt.format(d),
                "cliente": f"{c['first']} {c['last']}",
                "telefono": messy_phone(c["phone"]),
                "canal": rng.choice(channels),
                "producto": title,
                "cantidad": qty,
                "total": money,
                "estado": rng.choice(["pagado", "Pagado", "pagado ", "pendiente"]),
            }
        )
    rows.append(dict(rows[5]))  # staff typed the same order twice
    rows.append(dict(rows[11]))
    rows.append(
        {
            "fecha": "",
            "cliente": "Pedido sin datos",
            "telefono": "",
            "canal": "WhatsApp",
            "producto": "Pie de limón",
            "cantidad": 1,
            "total": "18",
            "estado": "pagado",
        }
    )
    rows.append(
        {
            "fecha": "31/11/2026",
            "cliente": "Fecha imposible",
            "telefono": "6000-0000",
            "canal": "Tienda",
            "producto": "Croissant de mantequilla",
            "cantidad": 2,
            "total": "5.50",
            "estado": "pagado",
        }
    )
    return rows


MESSAGES = [
    ("¿Hacen tortas personalizadas para cumpleaños? Es para el 14 de diciembre, unas 20 personas.", True),
    ("Quisiera cotizar 3 tortas para una boda pequeña en enero.", True),
    ("Necesito 50 empanadas para un evento de oficina el viernes, ¿me pueden dar precio?", True),
    ("¿Cuánto cuesta la torta de chocolate entera?", True),
    ("¿Qué precio tiene la docena de galletas de avena?", True),
    ("¿Hacen entregas en Costa del Este? ¿Cuánto cobran?", False),
    ("¿Llegan a San Miguelito o solo dentro de la ciudad?", False),
    ("Mi pedido de ayer llegó tarde y el pan estaba aplastado.", False),
    ("Me cobraron dos veces el pedido de la tienda en línea.", False),
    ("¿A qué hora abren los domingos?", False),
    ("¿Dónde queda el local? No lo encuentro en el mapa.", False),
    ("Me encantó el croissant, ¡gracias!", False),
    ("¿Tienen opciones sin gluten?", False),
]


def airtable():
    records = []
    for n in range(34):
        msg, _lead = rng.choice(MESSAGES)
        c = rng.choice(customers)
        created = when(rng.randint(1, 29)).astimezone(UTC)
        replied = None
        if rng.random() < 0.7:
            replied = (created + timedelta(minutes=rng.choice([12, 45, 90, 240, 600, 1500, 2900]))).isoformat()
        contact = c["email"] if n % 2 else messy_phone(c["phone"])
        records.append(
            {
                "id": f"rec{n:04d}xyz",
                "createdTime": created.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                "fields": {
                    "Name": f"{c['first']} {c['last']}",
                    "Contact": contact,
                    "Source": rng.choice(["Web form", "Instagram", "instagram DM"]),
                    "Message": msg,
                    **({"Replied at": replied} if replied else {}),
                },
            }
        )
    return {"records": records}


if __name__ == "__main__":
    FIXTURES.mkdir(exist_ok=True)
    (FIXTURES / "shopify_orders.json").write_text(json.dumps(shopify(), ensure_ascii=False, indent=1), encoding="utf-8")
    with open(FIXTURES / "sheet_orders.csv", "w", newline="", encoding="utf-8") as f:
        rows = sheet()
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (FIXTURES / "airtable_inquiries.json").write_text(
        json.dumps(airtable(), ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print("fixtures written to", FIXTURES)
