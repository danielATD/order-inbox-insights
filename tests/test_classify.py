import io
import json
import unittest
from datetime import datetime
from unittest import mock

from insights import classify
from insights.normalize import PANAMA, Inquiry


def inquiry(text, sid="rec1"):
    return Inquiry(sid, "Instagram", datetime(2026, 11, 2, tzinfo=PANAMA), "Ana", None, "a@x.com", text, None)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def opener_returning(text):
    calls = []

    def opener(request, timeout):
        calls.append(request)
        return FakeResponse(json.dumps({"content": [{"type": "text", "text": text}]}).encode())

    opener.calls = calls
    return opener


class Rules(unittest.TestCase):
    def test_spanish_examples(self):
        cases = {
            "Quisiera cotizar 3 tortas para una boda": ("custom_order", True),
            "¿Cuánto cuesta la torta de chocolate entera?": ("pricing", True),
            "¿Hacen entregas en Costa del Este?": ("delivery", False),
            "Mi pedido llegó tarde y el pan estaba aplastado": ("complaint", False),
            "¿A qué hora abren los domingos?": ("hours_location", False),
            "Me encantó el croissant": ("other", False),
        }
        for text, (category, lead) in cases.items():
            label = classify.offline(text)
            self.assertEqual((label["category"], label["is_lead"]), (category, lead), text)


class Validation(unittest.TestCase):
    def test_good_answer_is_accepted_even_with_text_around_it(self):
        self.assertEqual(
            classify.validate('Sure: {"category": "pricing", "is_lead": true}'),
            {"category": "pricing", "is_lead": True, "by": "claude"},
        )

    def test_contract_breaks_are_rejected(self):
        for raw in [
            "no json here",
            '{"category": "refund", "is_lead": true}',
            '{"category": "pricing", "is_lead": "yes"}',
            "{broken",
        ]:
            self.assertIsNone(classify.validate(raw), raw)


class ClaudeBackend(unittest.TestCase):
    def test_request_shape_and_key_in_header_only(self):
        opener = opener_returning('{"category": "delivery", "is_lead": false}')
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key", "ANTHROPIC_MODEL": "m"}):
            labels, report = classify.classify_all([inquiry("¿Llegan a Chorrera?")], True, opener)
        self.assertEqual(labels["rec1"]["category"], "delivery")
        self.assertEqual(report["fallbacks"], 0)
        req = opener.calls[0]
        self.assertEqual(req.full_url, "https://api.anthropic.com/v1/messages")
        self.assertEqual(req.get_header("X-api-key"), "test-key")
        body = json.loads(req.data)
        self.assertEqual(body["model"], "m")
        self.assertNotIn("test-key", req.data.decode())

    def test_invented_category_falls_back_to_rules_and_is_counted(self):
        opener = opener_returning('{"category": "refund", "is_lead": false}')
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "k"}):
            labels, report = classify.classify_all([inquiry("¿Cuánto cuesta el pie?")], True, opener)
        self.assertEqual(labels["rec1"], {"category": "pricing", "is_lead": True, "by": "rules"})
        self.assertEqual(report["fallbacks"], 1)

    def test_network_error_falls_back(self):
        def opener(request, timeout):
            raise OSError("down")

        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "k"}):
            labels, report = classify.classify_all([inquiry("hola")], True, opener)
        self.assertEqual(labels["rec1"]["by"], "rules")
        self.assertEqual(report["fallbacks"], 1)

    def test_missing_key_stops_with_a_clear_message(self):
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": ""}):
            with self.assertRaises(SystemExit):
                classify.classify_all([inquiry("hola")], True)


if __name__ == "__main__":
    unittest.main()
