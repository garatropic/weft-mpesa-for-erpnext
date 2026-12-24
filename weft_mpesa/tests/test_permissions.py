"""Native role permissions and company restrictions on both records and methods."""

import unittest
from unittest.mock import patch

import frappe

from weft_mpesa import invoice_prompt, reconciliation, stk_service
from weft_mpesa.configuration import BILL, COMPANY
from weft_mpesa.policies.reconciliation import HEADER
from weft_mpesa.routing import credentials_for

from .fixtures import company, mode, operator, paybill, sales_documents, settings

HISTORY = (
    "Weft Receipt Event",
    "Weft Verified Receipt",
    "Weft M-Pesa Transaction",
    "Weft Transaction Check",
    "Weft STK Request",
    "Weft Reconciliation",
)
REF = "Weft Payment Reference"


class TestPermissions(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)

    def test_native_permissions(self):
        manager = operator("rolemanager")
        staff = operator("rolestaff", "Accounts User")
        frappe.set_user(manager.name)
        for kind in (*HISTORY, REF, BILL, COMPANY):
            self.assertTrue(frappe.has_permission(kind, "read"), kind)
            self.assertEqual(
                bool(frappe.has_permission(kind, "create")), kind in (REF, BILL, COMPANY), kind
            )
            self.assertEqual(
                bool(frappe.has_permission(kind, "write")), kind in (BILL, COMPANY), kind
            )
            for action in ("delete", "cancel", "submit", "share", "export"):
                self.assertFalse(frappe.has_permission(kind, action), (kind, action))
        self.assertFalse(frappe.has_permission("Weft Sandbox Notice", "read"))
        self.assertTrue(frappe.get_meta("Weft Reconciliation Item").istable)
        for user in (staff.name, "Guest"):
            frappe.set_user(user)
            for kind in (*HISTORY, REF, BILL, COMPANY, "Weft Sandbox Notice"):
                self.assertFalse(frappe.has_permission(kind, "read"), (kind, user))

    def test_account_and_history_boundaries(self):
        owner, other = company("PM"), company("PO")
        settings(owner)
        account = paybill(owner, mode(owner), account_type="Till")
        _, invoice, _ = sales_documents(owner)
        invoice.submit()
        outsider = operator("pmother", scope=other)
        staff = operator("pmstaff", "Accounts User", scope=owner)
        manager = operator("pmmanager", scope=owner)
        frappe.set_user(manager.name)
        content = HEADER + "\n123460,RCPT1,2026-01-01,Payment,10,"
        name = reconciliation.import_statement(account.name, content)
        run = frappe.get_doc(reconciliation.RUN, name)
        run.check_permission("read")
        self.assertEqual(run.get("items")[0].transaction_id, "RCPT1")
        self.assertFalse(invoice_prompt.options(invoice.name).get("accounts"))
        for user in (staff, outsider):
            frappe.set_user(user.name)
            with self.assertRaises(frappe.PermissionError):
                run.check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                credentials_for(account.name)
            with self.assertRaises(frappe.PermissionError):
                reconciliation.import_statement(account.name, content)
            with (
                patch.object(reconciliation, "fetch") as provider,
                self.assertRaises(frappe.PermissionError),
            ):
                reconciliation.sync_now(account.name)
            provider.assert_not_called()
            with (
                patch.object(stk_service, "isolated", return_value=False),
                self.assertRaises(frappe.PermissionError),
            ):
                invoice_prompt.send(invoice.name, account.name, "0700000000", 1)
