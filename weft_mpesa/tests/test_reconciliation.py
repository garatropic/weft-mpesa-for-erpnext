import unittest
from dataclasses import replace
from decimal import Decimal
from unittest.mock import patch

import frappe

from weft_mpesa import operations
from weft_mpesa import reconciliation as service
from weft_mpesa.callback_store import retain
from weft_mpesa.daraja.callbacks import Notice
from weft_mpesa.daraja.evidence import Receipt
from weft_mpesa.policies.reconciliation import HEADER, parse_statement
from weft_mpesa.receipts import verify_and_store
from weft_mpesa.transactions import REGISTER

from .fixtures import company, mode, operator, paybill, settings


class TestReconciliation(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        owner = company("RC")
        settings(owner)
        self.bill = paybill(
            owner, mode(owner), auto_sync=1, consumer_key="sample", consumer_secret="test"
        )
        self.csv = (
            HEADER
            + "\n123460,PAY0001,2026-01-01,Payment,25.10,INV1\n123460,FEE001,2026-01-01,Fee,-1,"
        )

    def test_import(self):
        manager = operator("rcmgr", scope=frappe.get_doc("Company", self.bill.company))
        frappe.set_user(manager.name)

        def load(content):
            return frappe.get_doc(service.RUN, service.import_statement(self.bill.name, content))

        before = (frappe.db.count("Payment Entry"), frappe.db.count("GL Entry"))
        failed = load(self.csv.replace("123460,FEE", "222222,FEE"))
        self.assertEqual((failed.status, failed.rejected_rows), ("Failed", 2))
        self.assertNotIn("222222", failed.detail)
        self.assertEqual(frappe.db.count(REGISTER), 0)
        first = load(self.csv)
        self.assertEqual(first.imported, 2)
        self.assertEqual((first.checked, first.discovered, first.exceptions), (2, 1, 2))
        repeated = load(self.csv)
        self.assertEqual((repeated.discovered, repeated.skipped), (0, 2))
        self.assertEqual(before, (frappe.db.count("Payment Entry"), frappe.db.count("GL Entry")))
        self.assertEqual(frappe.db.count(REGISTER), 1)
        claim = Receipt("sandbox", "PAY0001", "123460", Decimal("25.10"), "INV1")

        verify_and_store(claim, lookup=lambda *_: replace(claim))
        self.assertEqual(load(self.csv).exceptions, 0)
        self.assertEqual(
            load(self.csv.replace("25.10", "26.20")).get("items")[0].outcome, "Conflict"
        )
        with self.assertRaises(frappe.PermissionError):
            first.save(ignore_permissions=True)

    def test_overlap_and_replay_queries(self):
        rows = [f"123460,RC{i},2026-01-01,Payment,4.50,INV1" for i in range(20)]

        def load(lines):
            key = service.import_statement(self.bill.name, HEADER + "\n" + "\n".join(lines))
            return frappe.get_doc(service.RUN, key)

        self.assertEqual(load(rows[:10]).imported, 10)
        overlap = load(rows[5:])
        self.assertEqual((overlap.imported, overlap.skipped), (10, 5))
        counts = []
        for lines in (rows[:1], rows):
            with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
                run = load(lines)
                counts.append(
                    sum(
                        "tabWeft M-Pesa Transaction" in str(call.args[0])
                        for call in sql.call_args_list
                        if call.args
                    )
                )
                inserts = [
                    call
                    for call in sql.call_args_list
                    if call.args
                    and "INSERT INTO" in str(call.args[0]).upper()
                    and "tabWeft Reconciliation Item" in str(call.args[0])
                ]
            self.assertEqual(len(inserts), 1)
            self.assertEqual(
                [item.transaction_id for item in run.get("items")],
                [f"RC{i}" for i in range(len(lines))],
            )
            self.assertEqual((run.imported, run.skipped), (0, len(lines)))
        self.assertGreater(counts[0], 0)
        self.assertEqual(counts[0], counts[1])
        changed = load(
            [rows[0].replace("4.50", "8.00"), "123460,FRESH,2026-01-01,Payment,3.00,INV2"]
        )
        self.assertEqual((changed.imported, changed.skipped, changed.rejected_rows), (1, 1, 0))
        self.assertEqual(changed.get("items")[0].outcome, "Conflict")
        self.assertEqual(
            frappe.db.get_value(REGISTER, dict(transaction_id="RC0"), "amount_kes"), "4.50"
        )

    @patch("weft_mpesa.reconciliation.isolated", return_value=False)
    @patch("weft_mpesa.reconciliation.fetch")
    def test_sync(self, fetch, _offline):
        fetch.return_value = parse_statement(self.csv, self.bill.shortcode)
        service.scheduled_sync(self.bill.name)
        service.scheduled_sync(self.bill.name)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(frappe.db.count(REGISTER), 1)
        fetch.return_value = None
        key = service.sync_now(self.bill.name)
        self.assertEqual(frappe.db.get_value(service.RUN, key, "status"), "Failed")
        self.assertEqual(service._latest(self.bill, status="Completed").source, "Scheduled")
        with (
            patch("weft_mpesa.reconciliation.isolated", return_value=True),
            self.assertRaises(frappe.ValidationError),
        ):
            service.sync_now(self.bill.name)
        self.assertEqual(fetch.call_count, 2)
        row = operations.portfolio(self.bill.company)[0]
        self.assertEqual(row.result, "Failed")
        self.assertTrue(row.last)
        fetch.return_value = []
        operations.run_sync(self.bill.name, True)
        operations.run_sync(self.bill.name, True)
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(operations.portfolio(self.bill.company)[0].result, "Empty")

    @patch("weft_mpesa.reconciliation.isolated", return_value=False)
    @patch("weft_mpesa.reconciliation.fetch")
    def test_confirm_independent_notice(self, fetch, _offline):
        retain(self.bill, Notice("PAY0001", Decimal("25.10"), "INV1", self.bill.shortcode))
        rows = parse_statement(self.csv, self.bill.shortcode)
        fetch.return_value = [replace(rows[0], confirmed=True)]
        for _ in range(2):
            key = service.sync_now(self.bill.name)
            self.assertEqual(frappe.db.get_value(service.RUN, key, "exceptions"), 0)
        self.assertEqual(frappe.db.count("Weft Verified Receipt"), 1)
        self.assertEqual(frappe.db.count(REGISTER), 1)

    def test_scope(self):
        other = company("RO")
        frappe.set_user(operator("rcother", scope=other).name)
        with self.assertRaises(frappe.PermissionError):
            service.import_statement(self.bill.name, self.csv)

    @patch("weft_mpesa.reconciliation.isolated", return_value=False)
    @patch("weft_mpesa.reconciliation.fetch")
    def test_overlapping_pull_and_stale_queue(self, fetch, _offline):
        def busy(*args):
            service.scheduled_sync(self.bill.name)
            with self.assertRaises(frappe.ValidationError):
                operations.run_sync(self.bill.name, False)
            return []

        fetch.side_effect = busy
        service.sync_now(self.bill.name)
        with self.assertRaises(frappe.ValidationError):
            operations.run_sync(self.bill.name, False, expected=[-1, -1])
        fetch.assert_called_once()
