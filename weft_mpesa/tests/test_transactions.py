import unittest
from dataclasses import replace
from decimal import Decimal

import frappe

from weft_mpesa.callback_store import retain
from weft_mpesa.daraja.callbacks import Notice
from weft_mpesa.daraja.evidence import Receipt
from weft_mpesa.patches.backfill_transactions import execute
from weft_mpesa.receipts import verify_and_store
from weft_mpesa.transactions import REGISTER

from .fixtures import company, mode, operator, paybill, settings


class TestTransactions(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.owner = company("TX")
        settings(self.owner)
        self.bill = paybill(self.owner, mode(self.owner))
        self.notice = Notice("TX0001", Decimal("25.10"), "INV1", self.bill.shortcode)

    def test_search_replay_and_scope(self):
        other = company("TY")
        settings(other)
        second = paybill(other, mode(other), "987654")
        manager = operator("txmanager", scope=self.owner)
        outsider = operator("txother", scope=other)
        retain(self.bill, Notice(checkout="Failed", merchant="M1", code="1032"))
        self.assertFalse(frappe.db.count(REGISTER))
        retain(self.bill, replace(self.notice, checkout="C1", merchant="M1", reference=""))
        retain(self.bill, self.notice)
        retain(self.bill, replace(self.notice, transaction="tx0001"))
        retain(second, replace(self.notice, shortcode=second.shortcode))
        self.assertEqual(frappe.db.count(REGISTER), 2)
        frappe.set_user(manager.name)
        names = frappe.get_list(REGISTER, filters={"transaction_id": "TX0001"}, pluck="name")
        self.assertEqual(len(names), 1)
        row = frappe.get_doc(REGISTER, names[0])
        self.assertEqual(
            (row.sources, row.status, row.payment_reference), ("C2B, STK", "Reported", "INV1")
        )
        with self.assertRaises(frappe.PermissionError):
            row.save(ignore_permissions=True)
        frappe.set_user(outsider.name)
        self.assertNotIn(row.name, frappe.get_list(REGISTER, pluck="name"))
        with self.assertRaises(frappe.PermissionError):
            frappe.get_doc(REGISTER, row.name).check_permission("read")

    def test_backfill_and_precedence(self):
        retain(self.bill, self.notice)
        claim = Receipt("sandbox", "TX0001", self.bill.shortcode, Decimal("25.10"), "INV1")
        result = verify_and_store(claim, lookup=lambda *_: replace(claim))
        self.assertEqual(
            frappe.db.get_value(REGISTER, {"receipt": result.receipt}, "status"), "Verified"
        )
        retain(self.bill, replace(self.notice, amount=Decimal("40")))
        self.assertEqual(
            frappe.db.get_value(REGISTER, {"receipt": result.receipt}, "status"), "Conflict"
        )
        frappe.db.delete(REGISTER, {"paybill": self.bill.name})
        for _ in range(2):
            execute()
            self.assertEqual(frappe.db.count(REGISTER), 1)
            row = frappe.get_doc(
                REGISTER, frappe.db.get_value(REGISTER, {"receipt": result.receipt}, "name")
            )
            self.assertEqual(
                (row.status, row.sources, row.amount_kes), ("Conflict", "C2B, Receipt", "25.10")
            )
