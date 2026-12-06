import unittest

from app.domain.contracts import POLICY, RECORDS, RELAY, ROUTE_A, ROUTE_B
from app.domain.relay import advise, apply, shared_pieces
from app.domain.stock import available_stock

QUERY = {"routes": [ROUTE_A, ROUTE_B], "reference": "R1"}
CONTEXT = {"actor": "bridge-keeper"}


def run(command, payload, records=RECORDS, minute=569, context=CONTEXT, policy=POLICY):
    return apply(command, {**QUERY, **payload, "minute": minute}, records, policy, context)


class RelayPlanTests(unittest.TestCase):
    def test_one_shared_piece_satisfies_both_stations(self):
        pieces = shared_pieces([ROUTE_A, ROUTE_B], RECORDS, POLICY, 569)
        self.assertEqual([piece["id"] for piece in pieces], ["YC-F1"])

    def test_late_order_advises_lock_before_deadline(self):
        advice = advise({**QUERY, "minute": 569}, RECORDS, POLICY, CONTEXT)
        self.assertEqual(advice["recommendation"], "lock_backup")
        self.assertEqual(advice["waiting_saving_cents"], RELAY["backup_fee_cents"])
        self.assertEqual(advice["latest_safe_handover_minute"], 580)

    def test_after_deadline_without_return_misses(self):
        advice = advise({**QUERY, "minute": 571}, RECORDS, POLICY, CONTEXT)
        self.assertEqual(advice["recommendation"], "miss")

    def test_returned_in_time_saves_the_lock_fee(self):
        advice = advise({**QUERY, "minute": 569, "handover_minute": 570}, RECORDS, POLICY, CONTEXT)
        self.assertEqual(advice["recommendation"], "wait_for_return")
        self.assertEqual(advice["waiting_saving_cents"], RELAY["backup_fee_cents"])
        self.assertEqual(advice["ready_minute"], 590)

    def test_return_at_the_edge_still_makes_the_opening(self):
        advice = advise({**QUERY, "minute": 579, "handover_minute": 580}, RECORDS, POLICY, CONTEXT)
        self.assertEqual(advice["ready_minute"], 600)
        self.assertEqual(advice["recommendation"], "wait_for_return")

    def test_return_too_late_forces_backup_or_miss(self):
        late = advise({**QUERY, "minute": 585, "handover_minute": 585}, RECORDS, POLICY, CONTEXT)
        self.assertEqual(late["recommendation"], "miss")
        held = advise({**QUERY, "minute": 585, "handover_minute": 585, "backup_locked": True},
                     RECORDS, POLICY, CONTEXT)
        self.assertEqual(held["recommendation"], "use_backup")
        self.assertEqual(held["waiting_saving_cents"], 0)

    def test_no_shared_piece_means_miss(self):
        light = {**ROUTE_B, "load_limit_g": 200}
        advice = advise({"routes": [ROUTE_A, light], "reference": "R2", "minute": 569},
                        RECORDS, POLICY, CONTEXT)
        self.assertEqual(advice["recommendation"], "miss")
        self.assertIsNone(advice["choice"])


class RelayFlowTests(unittest.TestCase):
    def test_backup_blocks_after_deadline_but_holds_one_piece(self):
        held = run("lock_backup", {})["changes"][0]
        self.assertEqual(held["fee_cents"], RELAY["backup_fee_cents"])
        with self.assertRaisesRegex(ValueError, "九点半"):
            run("lock_backup", {"reference": "R2"}, records=RECORDS + [held], minute=571)
        again = run("lock_backup", {}, records=RECORDS + [held], minute=571)
        self.assertEqual(again["changes"], [])
        self.assertEqual(again["response"]["id"], held["id"])
        stock = available_stock(RECORDS + [held], 569)
        self.assertEqual(stock["YC-F1"], 1)
        self.assertEqual(run("plan_relay", {}, records=RECORDS + [held])["response"]["backup_locked"], True)

    def test_handover_uses_actual_time_and_transfer_needs_it(self):
        with self.assertRaisesRegex(ValueError, "还箱"):
            run("transfer_bundle", {}, minute=595)
        handover = run("record_handover", {"handover_minute": 572}, minute=575)["changes"][0]
        self.assertEqual(handover["ready_minute"], 592)
        with self.assertRaisesRegex(ValueError, "二十分钟"):
            run("transfer_bundle", {}, records=RECORDS + [handover], minute=590)
        transfer = run("transfer_bundle", {}, records=RECORDS + [handover], minute=592)["changes"][0]
        self.assertEqual(transfer["arrived_minute"], 592)

    def test_late_handover_is_recorded_against_actual_time(self):
        handover = run("record_handover", {"handover_minute": 584}, minute=586)["changes"][0]
        self.assertTrue(handover["late"])
        self.assertEqual(handover["ready_minute"], 604)

    def test_handover_rejects_future_time(self):
        with self.assertRaisesRegex(ValueError, "不能晚于"):
            run("record_handover", {"handover_minute": 575}, minute=569)

    def test_inspection_retry_does_not_add_a_piece(self):
        handover = run("record_handover", {"handover_minute": 569}, minute=570)["changes"][0]
        transfer = run("transfer_bundle", {}, records=RECORDS + [handover], minute=590)["changes"][0]
        first = run("inspect_bundle", {"piece": "YC-F1"}, records=RECORDS + [handover, transfer], minute=594)
        inspected = first["changes"][0]
        self.assertEqual(inspected["pieces"], ["YC-F1"])
        repeated = run("inspect_bundle", {"piece": "YC-F1"},
                       records=RECORDS + [handover, transfer, inspected], minute=599)
        self.assertEqual(repeated["changes"], [])
        self.assertEqual(repeated["response"]["pieces"], ["YC-F1"])

    def test_receipt_requires_inspection(self):
        handover = run("record_handover", {"handover_minute": 569}, minute=570)["changes"][0]
        transfer = run("transfer_bundle", {}, records=RECORDS + [handover], minute=590)["changes"][0]
        with self.assertRaisesRegex(ValueError, "验好"):
            run("receive_bundle", {}, records=RECORDS + [handover, transfer], minute=595)
        inspected = run("inspect_bundle", {"piece": "YC-F1"},
                        records=RECORDS + [handover, transfer], minute=595)["changes"][0]
        received = run("receive_bundle", {}, records=RECORDS + [handover, transfer, inspected],
                       minute=596)["changes"][0]
        self.assertEqual(received["pieces"], ["YC-F1"])

    def test_inspection_needs_transfer_first(self):
        with self.assertRaisesRegex(ValueError, "转运"):
            run("inspect_bundle", {"piece": "YC-F1"}, minute=595)


class RelayChainTests(unittest.TestCase):
    def chain(self, records=None):
        records = RECORDS if records is None else records
        handover = run("record_handover", {"handover_minute": 569}, records=records, minute=575)["changes"][0]
        records = records + [handover]
        transfer = run("transfer_bundle", {}, records=records, minute=589)["changes"][0]
        records = records + [transfer]
        inspection = run("inspect_bundle", {"piece": "YC-F1"}, records=records, minute=594)["changes"][0]
        return records + [inspection]

    def test_chain_carries_across_actors_by_reference(self):
        handover = run("record_handover", {"handover_minute": 569}, minute=575,
                       context={"actor": "front-desk"})["changes"][0]
        transfer = run("transfer_bundle", {}, records=RECORDS + [handover], minute=589,
                       context={"actor": "runner"})["changes"][0]
        inspection = run("inspect_bundle", {"piece": "YC-F1"}, records=RECORDS + [handover, transfer],
                         minute=594, context={"actor": "back-desk"})["changes"][0]
        receipt = run("receive_bundle", {}, records=RECORDS + [handover, transfer, inspection],
                      minute=595, context={"actor": "stage-hand"})["changes"][0]
        self.assertEqual(receipt["pieces"], ["YC-F1"])

    def test_handover_before_return_window_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "九点"):
            run("record_handover", {"handover_minute": 539}, minute=545)

    def test_inspection_piece_must_match_locked_backup(self):
        held = run("lock_backup", {"choice": "YC-F1"}, minute=569)["changes"][0]
        handover = run("record_handover", {"handover_minute": 569}, records=RECORDS + [held],
                       minute=575)["changes"][0]
        transfer = run("transfer_bundle", {}, records=RECORDS + [held, handover], minute=589)["changes"][0]
        with self.assertRaisesRegex(ValueError, "不一致"):
            run("inspect_bundle", {"piece": "YC-F2"}, records=RECORDS + [held, handover, transfer], minute=594)
