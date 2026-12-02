import unittest

from insights import normalize as n


class Phones(unittest.TestCase):
    def test_every_format_staff_type_becomes_one(self):
        for raw in ["63781234", "6378-1234", "+507 6378 1234", "50763781234", "(6378) 1234", "+507-63781234"]:
            self.assertEqual(n.phone(raw), "+50763781234", raw)

    def test_landlines_and_garbage_are_rejected_not_guessed(self):
        for raw in ["", None, "2201234", "12345678", "+1 555 0100", "abc"]:
            self.assertIsNone(n.phone(raw), raw)

    def test_contact_field_splits_email_and_phone(self):
        self.assertEqual(n.contact("Ana@Example.com "), (None, "ana@example.com"))
        self.assertEqual(n.contact("6378-1234"), ("+50763781234", None))


class Money(unittest.TestCase):
    def test_balboa_dollar_and_comma_decimals(self):
        cases = {
            "B/. 12.50": 12.5,
            "$12.50": 12.5,
            "12,50": 12.5,
            "12,5": 12.5,
            "18": 18.0,
            "1,250.00": 1250.0,
            "b/.7": 7.0,
            "USD 3.25": 3.25,
        }
        for raw, value in cases.items():
            self.assertEqual(n.money(raw), value, raw)

    def test_not_an_amount_raises(self):
        with self.assertRaises(ValueError):
            n.money("gratis")


class Dates(unittest.TestCase):
    def test_day_first_in_three_formats(self):
        for raw in ["02/11/2026", "02-11-26", "2026-11-02"]:
            d = n.sheet_date(raw)
            self.assertEqual((d.year, d.month, d.day), (2026, 11, 2), raw)

    def test_impossible_date_raises(self):
        with self.assertRaises(ValueError):
            n.sheet_date("31/11/2026")

    def test_utc_timestamps_move_to_panama_time(self):
        d = n.iso("2026-11-02T03:00:00.000Z")
        self.assertEqual((d.day, d.hour), (1, 22))
        self.assertEqual(d.utcoffset().total_seconds(), -5 * 3600)


class Channels(unittest.TestCase):
    def test_spelling_variants(self):
        self.assertEqual(n.channel("whatsapp"), "WhatsApp")
        self.assertEqual(n.channel("WA"), "WhatsApp")
        self.assertEqual(n.channel("llamada "), "Phone")
        self.assertEqual(n.channel("Tienda"), "Walk-in")
        self.assertEqual(n.channel("instagram DM"), "Instagram")
        self.assertEqual(n.channel("fax"), "Other")


ROW = {
    "fecha": "02/11/2026",
    "cliente": "Ana Ríos",
    "telefono": "6378-1234",
    "canal": "WhatsApp",
    "producto": "Pie de limón",
    "cantidad": "1",
    "total": "B/. 18.00",
    "estado": "Pagado ",
}


class Sheet(unittest.TestCase):
    def test_duplicate_rows_are_merged_and_reported(self):
        q = n.Quality()
        orders = n.from_sheet([ROW, dict(ROW)], q)
        self.assertEqual(len(orders), 1)
        self.assertEqual(q.duplicates, [("sheet", "row 3", "row 2")])

    def test_bad_rows_are_dropped_with_a_reason(self):
        q = n.Quality()
        rows = [dict(ROW, fecha=""), dict(ROW, total="?"), dict(ROW, telefono="")]
        self.assertEqual(n.from_sheet(rows, q), [])
        reasons = [r for _, _, r in q.dropped]
        self.assertIn("not a date: ''", reasons)
        self.assertIn("not an amount: '?'", reasons)
        self.assertTrue(any("no valid phone" in r for r in reasons))

    def test_status_is_read_after_trimming(self):
        q = n.Quality()
        [order] = n.from_sheet([ROW], q)
        self.assertTrue(order.paid)
        self.assertEqual(order.channel, "WhatsApp")


class Shopify(unittest.TestCase):
    def test_cancelled_orders_are_left_out(self):
        q = n.Quality()
        payload = {"orders": [{"name": "#1", "cancelled_at": "2026-11-01T10:00:00-05:00"}]}
        self.assertEqual(n.from_shopify(payload, q), [])
        self.assertEqual(q.dropped, [("shopify", "#1", "cancelled order")])

    def test_email_is_lowercased_and_missing_phone_is_none(self):
        q = n.Quality()
        payload = {
            "orders": [
                {
                    "name": "#2",
                    "created_at": "2026-11-01T10:00:00-05:00",
                    "total_price": "9.00",
                    "financial_status": "pending",
                    "customer": {"first_name": "Ana", "email": "ANA@X.COM"},
                    "line_items": [{"title": "Pan", "quantity": 2, "price": "4.50"}],
                }
            ]
        }
        [o] = n.from_shopify(payload, q)
        self.assertEqual((o.email, o.phone, o.paid, o.items), ("ana@x.com", None, False, [("Pan", 2, 9.0)]))


if __name__ == "__main__":
    unittest.main()
