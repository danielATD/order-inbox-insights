"""End to end on the fixtures: the answers must match numbers computed by hand from the raw files."""

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from insights import __main__ as cli
from insights import sources, store
from insights.normalize import money

FIX = Path(__file__).resolve().parent.parent / "fixtures"


class Offline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.answers, cls.quality, cls.meta = cli.run(out=cls.tmp.name)
        cls.by_id = {a["id"]: a for a in cls.answers}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_online_store_revenue_matches_the_raw_json(self):
        raw = json.loads((FIX / "shopify_orders.json").read_text())["orders"]
        expected = round(
            sum(float(o["total_price"]) for o in raw if o["financial_status"] == "paid" and not o["cancelled_at"]), 2
        )
        rows = {r[0]: r for r in self.by_id["revenue_by_channel"]["rows"]}
        self.assertEqual(rows["Online store"][2], expected)

    def test_sheet_revenue_matches_the_raw_csv_minus_dropped_and_duplicates(self):
        with open(FIX / "sheet_orders.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        bad = {int(i.split()[1]) for s, i, _ in self.quality["dropped"] if s == "sheet"}
        dup = {int(i.split()[1]) for s, i, _ in self.quality["duplicates"]}
        expected = round(
            sum(
                money(r["total"])
                for n, r in enumerate(rows, start=2)
                if n not in bad | dup and r["estado"].strip().lower() == "pagado"
            ),
            2,
        )
        got = sum(r[2] for r in self.by_id["revenue_by_channel"]["rows"] if r[0] != "Online store")
        self.assertAlmostEqual(got, expected, places=2)

    def test_every_input_row_is_accounted_for(self):
        q = self.quality
        db = __import__("sqlite3").connect(Path(self.tmp.name) / "insights.db")
        orders = db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        inquiries = db.execute("SELECT COUNT(*) FROM inquiries").fetchone()[0]
        dropped = {s: sum(1 for d in q["dropped"] if d[0] == s) for s in q["rows_in"]}
        self.assertEqual(
            orders,
            q["rows_in"]["shopify"]
            + q["rows_in"]["sheet"]
            - dropped["shopify"]
            - dropped["sheet"]
            - len(q["duplicates"]),
        )
        self.assertEqual(inquiries, q["rows_in"]["airtable"] - dropped["airtable"])

    def test_known_messy_rows_are_caught(self):
        reasons = [r for _, _, r in self.quality["dropped"]]
        self.assertIn("not a date: '31/11/2026'", reasons)
        self.assertEqual(len(self.quality["duplicates"]), 2)

    def test_leads_to_follow_up_are_unanswered_leads_without_a_later_order(self):
        db = __import__("sqlite3").connect(Path(self.tmp.name) / "insights.db")
        for source_id, created, *_ in self.by_id["leads_to_follow_up"]["rows"]:
            lead, replied, customer = db.execute(
                "SELECT is_lead, replied_at, customer_id FROM inquiries WHERE source_id = ?", (source_id,)
            ).fetchone()
            self.assertEqual((lead, replied), (1, None))
            later = db.execute(
                "SELECT COUNT(*) FROM orders WHERE customer_id = ? AND created_at >= ?", (customer, created)
            ).fetchone()[0]
            self.assertEqual(later, 0)

    def test_outputs_are_written(self):
        html = (Path(self.tmp.name) / "dashboard.html").read_text()
        self.assertIn("<svg", html)
        self.assertIn("Data quality", html)
        self.assertEqual(self.meta["mode"], "offline fixtures")


class Identity(unittest.TestCase):
    def test_phone_and_email_join_through_a_shared_record(self):
        ids = store.Identities()
        ids.link("p:+50761111111", "e:a@x.com")  # a Shopify order with both
        ids.link("p:+50761111111")  # a WhatsApp order
        ids.link("e:a@x.com")  # a web form question
        ids.link("p:+50762222222")  # someone else
        self.assertEqual(ids.find("e:a@x.com"), ids.find("p:+50761111111"))
        self.assertNotEqual(ids.find("p:+50762222222"), ids.find("e:a@x.com"))


class LivePagination(unittest.TestCase):
    """The live readers, with the network replaced by canned pages."""

    def test_shopify_follows_link_header(self):
        pages = {
            "https://s.myshopify.com/admin/api/2024-10/orders.json?status=any&limit=250": (
                {"orders": [{"id": 1}]},
                '<https://s.myshopify.com/next>; rel="next"',
            ),
            "https://s.myshopify.com/next": ({"orders": [{"id": 2}]}, ""),
        }
        seen = []

        def opener(request, timeout):
            seen.append(request.get_header("X-shopify-access-token"))
            body, link = pages[request.full_url]
            return Fake(json.dumps(body).encode(), {"Link": link})

        env = {"SHOPIFY_STORE": "s.myshopify.com", "SHOPIFY_ADMIN_TOKEN": "t"}
        with mock.patch.dict("os.environ", env):
            result = sources.shopify(live=True, opener=opener)
        self.assertEqual([o["id"] for o in result["orders"]], [1, 2])
        self.assertEqual(seen, ["t", "t"])

    def test_airtable_follows_offset(self):
        def opener(request, timeout):
            if "offset=" in request.full_url:
                return Fake(json.dumps({"records": [{"id": "b"}]}).encode(), {})
            return Fake(json.dumps({"records": [{"id": "a"}], "offset": "itr/1"}).encode(), {})

        env = {"AIRTABLE_TOKEN": "t", "AIRTABLE_BASE_ID": "app1"}
        with mock.patch.dict("os.environ", env):
            result = sources.airtable(live=True, opener=opener)
        self.assertEqual([r["id"] for r in result["records"]], ["a", "b"])

    def test_missing_setting_stops(self):
        with mock.patch.dict("os.environ", {"SHOPIFY_STORE": ""}):
            with self.assertRaises(SystemExit):
                sources.shopify(live=True)


class Fake:
    def __init__(self, body, headers):
        self.body, self.headers = body, headers

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


if __name__ == "__main__":
    unittest.main()
