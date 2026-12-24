import unittest
from dataclasses import replace
from decimal import Decimal

import frappe

from weft_mpesa.daraja.evidence import Receipt, Verdict
from weft_mpesa.receipts import EVENT, RECEIPT, verify_and_store

from .fixtures import company, mode, operator, paybill, settings


class TestReceipts(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.owner = company("RC")
        settings(self.owner)
        bill = paybill(self.owner, mode(self.owner))
        self.claim = Receipt("sandbox", "SYNTH1", bill.shortcode, Decimal("10.00"), "")

    def store(self, claim):
        return verify_and_store(claim, lookup=lambda *_: replace(claim))

    def test_replay_and_conflict(self):
        claim = self.claim
        self.assertEqual(
            verify_and_store(claim, lookup=lambda *_: None).verdict, Verdict.INCONCLUSIVE
        )
        self.assertFalse(frappe.db.count(RECEIPT))
        result = self.store(claim)
        self.assertEqual(result.verdict, Verdict.VERIFIED)
        self.assertEqual(self.store(claim), result)
        self.assertEqual(self.store(replace(claim, transaction=claim.transaction.lower())), result)
        self.assertEqual(frappe.db.count(EVENT), 1)
        for changed in (replace(claim, amount=Decimal("11")), replace(claim, reference="OTHER")):
            self.assertEqual(self.store(changed).verdict, Verdict.CONFLICT)
        self.assertEqual(frappe.db.count(EVENT), 3)
        self.assertEqual(frappe.db.count(RECEIPT), 1)
        doc = frappe.get_doc(RECEIPT, result.receipt)
        self.assertFalse(doc.payment_reference)
        self.assertEqual(doc.amount_kes, "10.00")

    def test_scope_and_immutability(self):
        other = company("XX")
        manager = operator("rcmanager", scope=self.owner)
        outsider = operator("rcother", scope=other)
        key = self.store(self.claim).receipt
        doc = frappe.get_doc(RECEIPT, key)
        doc.amount_kes = "100"
        with self.assertRaises(frappe.PermissionError):
            doc.save(ignore_permissions=True)
        with self.assertRaises(frappe.PermissionError):
            frappe.delete_doc(RECEIPT, key, ignore_permissions=True, force=True)
        frappe.set_user(manager.name)
        self.assertIn(key, frappe.get_list(RECEIPT, pluck="name"))
        for method in ("save", "cancel", "delete"):
            action = getattr(frappe.get_doc(RECEIPT, key), method)
            with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
                action()
        frappe.set_user(outsider.name)
        self.assertNotIn(key, frappe.get_list(RECEIPT, pluck="name"))
        self.assertFalse(frappe.get_list(EVENT))
        with self.assertRaises(frappe.PermissionError):
            frappe.get_doc(RECEIPT, key).check_permission("read")
        with self.assertRaises(frappe.PermissionError):
            self.store(self.claim)
