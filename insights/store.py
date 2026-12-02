"""Load the normalized rows into SQLite, with one customer id across all sources.

A customer is whoever shares a phone or an email with another record. Shopify
orders often carry both, which is what ties a WhatsApp order (phone only) to a
web form question (email only).
"""

import sqlite3

SCHEMA = """
CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, phone TEXT, email TEXT);
CREATE TABLE orders (
  id INTEGER PRIMARY KEY, source TEXT NOT NULL, source_id TEXT NOT NULL, channel TEXT NOT NULL,
  created_at TEXT NOT NULL, customer_id INTEGER REFERENCES customers(id),
  total REAL NOT NULL CHECK (total >= 0), paid INTEGER NOT NULL,
  UNIQUE (source, source_id)
);
CREATE TABLE order_items (
  order_id INTEGER REFERENCES orders(id), product TEXT NOT NULL, quantity INTEGER NOT NULL, line_total REAL NOT NULL
);
CREATE TABLE inquiries (
  id INTEGER PRIMARY KEY, source_id TEXT UNIQUE NOT NULL, channel TEXT NOT NULL, created_at TEXT NOT NULL,
  customer_id INTEGER REFERENCES customers(id), message TEXT NOT NULL, replied_at TEXT,
  category TEXT NOT NULL, is_lead INTEGER NOT NULL, labeled_by TEXT NOT NULL
);
"""


class Identities:
    """Union-find over phone and email keys."""

    def __init__(self):
        self.parent = {}

    def find(self, key):
        self.parent.setdefault(key, key)
        while self.parent[key] != key:
            self.parent[key] = self.parent[self.parent[key]]
            key = self.parent[key]
        return key

    def link(self, *keys):
        keys = [k for k in keys if k]
        for other in keys[1:]:
            self.parent[self.find(other)] = self.find(keys[0])


def load(orders, inquiries, labels, path=":memory:"):
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    ids = Identities()
    records = orders + inquiries
    for r in records:
        ids.link(r.phone and "p:" + r.phone, r.email and "e:" + r.email)

    customer_of, people = {}, {}
    for r in records:
        root = ids.find(("p:" + r.phone) if r.phone else ("e:" + r.email))
        person = people.setdefault(root, {"name": r.customer_name, "phone": None, "email": None})
        person["phone"] = person["phone"] or r.phone
        person["email"] = person["email"] or r.email
        customer_of[id(r)] = root
    row_of = {}
    for n, (root, p) in enumerate(sorted(people.items()), start=1):
        db.execute("INSERT INTO customers VALUES (?,?,?,?)", (n, p["name"], p["phone"], p["email"]))
        row_of[root] = n

    for o in orders:
        cur = db.execute(
            "INSERT INTO orders (source, source_id, channel, created_at, customer_id, total, paid)"
            " VALUES (?,?,?,?,?,?,?)",
            (
                o.source,
                o.source_id,
                o.channel,
                o.created_at.isoformat(),
                row_of[customer_of[id(o)]],
                o.total,
                int(o.paid),
            ),
        )
        db.executemany("INSERT INTO order_items VALUES (?,?,?,?)", [(cur.lastrowid, *item) for item in o.items])
    for q in inquiries:
        label = labels[q.source_id]
        db.execute(
            "INSERT INTO inquiries (source_id, channel, created_at, customer_id, message, replied_at, category,"
            " is_lead, labeled_by) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                q.source_id,
                q.channel,
                q.created_at.isoformat(),
                row_of[customer_of[id(q)]],
                q.message,
                q.replied_at.isoformat() if q.replied_at else None,
                label["category"],
                int(label["is_lead"]),
                label["by"],
            ),
        )
    db.commit()
    return db
