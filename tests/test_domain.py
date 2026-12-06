import unittest

from app.domain.contracts import DEMOS, OTHER_POLICY, POLICY, RECORDS, ROUTE_A, ROUTE_B
from app.domain.engine import evaluate
from app.domain.workflow import apply


class CaseInsertMatch(unittest.TestCase):
    def test_demos(self):
        for query, expected in DEMOS:
            items = evaluate(query, RECORDS, POLICY, {})["items"]
            self.assertEqual(items[0]["id"] if items else None, expected)

    def test_locked_or_material_channel(self):
        result = evaluate(DEMOS[0][0], RECORDS, OTHER_POLICY, {})
        self.assertEqual(result["unmatched_routes"], ["port", "river"])

    def test_rotate_to_fit(self):
        reversed_box = {**ROUTE_A, "case_mm": [282, 361, 50], "puppet_mm": [221, 306, 24]}
        result = evaluate({"routes": [reversed_box], "budget_cents": 3100}, RECORDS, POLICY, {})
        self.assertTrue(result["items"][0]["allocation"][0]["rotated"])

    def test_combination_uses_stock_quantity(self):
        single = [dict(row, stock=1) if row["id"] == "YC-F1" else row for row in RECORDS]
        query = {"routes": [ROUTE_A, {**ROUTE_A, "route": "south"}], "budget_cents": 4000}
        self.assertEqual(evaluate(query, single, POLICY, {})["items"], [])

    def test_reserve_issue_keeps_stock_occupied(self):
        payload = {**DEMOS[1][0], "reference": "R1", "minute": 330}
        context = {"actor": "storehouse"}
        held = apply("reserve_bundle", payload, RECORDS, POLICY, context)["changes"][0]
        issued = apply("issue_bundle", {**payload, "minute": 340}, RECORDS + [held], POLICY, context)["changes"][0]
        self.assertEqual(issued["status"], "issued")
        original = [dict(row, stock=1) if row["id"] == "YC-F2" else row for row in RECORDS]
        after = evaluate({**payload, "minute": 400}, original + [issued], POLICY, context)
        self.assertEqual(after["items"][0]["id"], "YC-F1")

    def test_expiry_and_actor_ownership(self):
        payload = {**DEMOS[1][0], "reference": "R1", "minute": 330}
        held = apply("reserve_bundle", payload, RECORDS, POLICY, {"actor": "owner"})["changes"][0]
        with self.assertRaises(ValueError):
            apply("release_bundle", payload, RECORDS + [held], POLICY, {"actor": "other"})
        with self.assertRaises(ValueError):
            apply("issue_bundle", {**payload, "minute": 355}, RECORDS + [held], POLICY, {"actor": "owner"})

    def test_duplicate_route_is_invalid(self):
        with self.assertRaises(ValueError):
            evaluate({"routes": [ROUTE_B, ROUTE_B], "budget_cents": 3000}, RECORDS, POLICY, {})
