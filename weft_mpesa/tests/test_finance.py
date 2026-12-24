import unittest
from dataclasses import replace
from decimal import Decimal

import frappe
from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return
from frappe.utils import today

from weft_mpesa import posting
from weft_mpesa.daraja.evidence import Receipt
from weft_mpesa.finance import accounting
from weft_mpesa.receipts import verify_and_store

from .fixtures import company, mode, paybill, sales_document, settings


class TestFinance(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.company = company("FN")
        self.settings = settings(self.company, approval_policy="Single approver")
        self.bill = paybill(self.company, mode(self.company))
        self.customer, self.invoice = sales_document(self.company)
        self.invoice.submit()
        alias = frappe.get_doc(
            doctype="Weft Payment Reference",
            company=self.company.name,
            invoice=self.invoice.name,
            customer=self.customer.name,
        ).insert()
        claim = Receipt(
            "sandbox", "FINPAY1", self.bill.shortcode, Decimal("700"), alias.payment_reference
        )
        self.key = verify_and_store(claim, lookup=lambda *_: replace(claim)).receipt
        posting.process(self.key)
        self.entry = frappe.get_doc(
            "Payment Entry", frappe.db.get_value("Weft Posting", self.key, "entry")
        )

    def test_return(self):
        note = make_sales_return(self.invoice.name)
        note.update_outstanding_for_self = 1
        note.insert().submit()
        accounting.pay(self.entry, self.bill, Decimal(125), "REF2", today(), note.name)
        self.assertEqual(note.reload().outstanding_amount, -375)

    def act(self, result, action, **data):
        from weft_mpesa.finance import service

        current = service.status(result["operation"], result["request_id"])
        service.act(result["operation"], result["request_id"], current["revision"], action, data)
        return service.status(result["operation"], result["request_id"])

    def proof(self):
        return (
            frappe.get_doc(
                doctype="File",
                file_name="proof.txt",
                content="Synthetic evidence",
                is_private=1,
                attached_to_doctype="Payment Entry",
                attached_to_name=self.entry.name,
            )
            .insert()
            .name
        )

    def refund(self, proof, key="request-first", amount="120"):
        from weft_mpesa.finance import service

        return service.submit(
            "refund",
            key,
            self.key,
            dict(amount=amount, reason="Overpayment", evidence=proof, destination="254700000001"),
        )

    def test_reservation(self):
        proof = self.proof()
        result = self.refund(proof)
        self.assertEqual(self.refund(proof), result)
        with self.assertRaises(frappe.ValidationError):
            self.refund(proof, "request-second")
        self.act(result, "Decline")
        self.assertEqual(self.refund(proof, "request-third")["status"], "Awaiting approval")

    def test_approved_reallocation(self):
        from weft_mpesa.finance import service

        result = service.submit(
            "reallocation",
            "alloc-first",
            self.key,
            dict(
                revision=str(self.entry.modified),
                targets={self.invoice.name: "350"},
                reason="Leave credit",
            ),
        )
        self.assertEqual(self.act(result, "Approve")["status"], "Completed")
        self.assertEqual(self.invoice.reload().outstanding_amount, 150)
        self.assertEqual(accounting.credit(self.entry.reload()), 350)

    def test_reversal_review(self):
        from weft_mpesa.finance import service

        from .fixtures import operator

        proof = self.proof()
        frappe.db.set_value(self.settings.doctype, self.settings.name, "manual_verification", 1)
        result = service.submit(
            "reversal",
            "reverse-first",
            "",
            dict(
                account=self.bill.name,
                original="FINPAY1",
                code="REV1",
                event_date=today(),
                amount="700",
                reason="Provider reversal",
            ),
        )
        with self.assertRaises(frappe.ValidationError):
            self.act(result, "Approve")
        frappe.set_user(operator("reviewer", scope=self.company).name)
        self.act(
            result,
            "Verify",
            proof=proof,
            original="FINPAY1",
            code="REV1",
            shortcode=self.bill.shortcode,
            event_date=today(),
            amount="700",
            kind="Weft Reversal",
        )
        self.assertEqual(self.act(result, "Approve")["status"], "Completed")
        self.assertEqual(self.invoice.reload().outstanding_amount, 500)

    def test_automatic_refund_timeout_keeps_reservation(self):
        from unittest.mock import patch

        from weft_mpesa.finance import payout

        from .fixtures import operator

        proof = self.proof()
        checker = operator("checker", scope=self.company)
        frappe.db.set_value(
            self.settings.doctype, self.settings.name, dict(auto_refund=1, manual_verification=1)
        )
        route = dict(
            ledger=self.bill.collection_account,
            shortcode="123456",
            max_kes=200,
            key="demo",
            secret="demo",
            initiator="demo",
            credential="demo",
            result_url="https://example.org/result",
            timeout_url="https://example.org/timeout",
        )
        with (
            patch.object(payout, "mapping", return_value=route),
            patch.object(payout, "isolated", return_value=False),
            patch.object(payout, "send", return_value="Unknown") as send,
            patch.object(frappe.db, "commit"),
        ):
            result = self.refund(proof)
            self.act(result, "Approve")
            send.assert_not_called()
            frappe.set_user(checker.name)
            self.act(result, "Confirm recipient", number="254700000001", proof=proof)
            frappe.set_user("Administrator")
            doc = frappe.get_doc("Weft Refund Request", result["request_id"])
            self.assertEqual(doc.transfer_state, "Unknown")
            self.assertTrue(doc.reserved)
            self.assertFalse(doc.outcome)
            for action in ("Send Refund", "Start execution"):
                with self.assertRaises(frappe.ValidationError):
                    self.act(result, action, recipient="254700000001")
            send.assert_called_once()
            self.assertEqual(accounting.credit(self.entry), 200)
            from weft_mpesa.finance import events

            frappe.set_user(checker.name)
            self.act(result, "Report transfer", code="WALLET1", event_date=today())
            with self.assertRaises(frappe.ValidationError):
                events.identity(self.bill, "WALLET1", today(), funding=route["shortcode"])

    def test_portal(self):
        from .fixtures import operator

        proof = self.proof()
        frappe.db.set_value(self.settings.doctype, self.settings.name, "manual_verification", 1)
        checker = operator("checker", scope=self.company)
        self.assertEqual(accounting.credit(self.entry), 200)
        for amount, code, remaining in (("120", "RETURN1", 80), ("80", "RETURN2", 0)):
            result = self.refund(proof, "request-" + code, amount)
            self.act(result, "Approve")
            frappe.set_user(checker.name)
            self.act(result, "Confirm recipient", number="254700000001", proof=proof)
            frappe.set_user("Administrator")
            self.act(result, "Start execution", recipient="254700000001")
            reported = self.act(result, "Report transfer", code=code, event_date=today())
            self.assertEqual(
                str(
                    frappe.db.get_value("Weft Refund Request", reported["request_id"], "event_date")
                ),
                today(),
            )
            details = dict(
                proof=proof,
                original="FINPAY1",
                code=code,
                shortcode=self.bill.shortcode,
                event_date=today(),
                amount=amount,
                kind="Weft Refund Request",
                recipient="254700000001",
                payer="254700000001",
            )
            with self.assertRaises(frappe.ValidationError):
                self.act(result, "Verify", **details)
            frappe.set_user(checker.name)
            self.assertEqual(self.act(result, "Verify", **details)["status"], "Completed")
            frappe.set_user("Administrator")
            self.assertEqual(accounting.credit(self.entry.reload()), remaining)
        cash = frappe.get_all(
            "GL Entry",
            filters=dict(
                company=self.company.name, account=self.bill.collection_account, is_cancelled=0
            ),
            fields=["debit", "credit"],
        )
        self.assertEqual(sum(row.debit - row.credit for row in cash), 500)
        ledger = frappe.get_all(
            "Payment Ledger Entry",
            filters=dict(company=self.company.name, party=self.customer.name, delinked=0),
            fields=["amount"],
        )
        self.assertEqual(sum(row.amount for row in ledger), 0)
        self.assertEqual(self.invoice.reload().outstanding_amount, 0)

    def test_match(self):
        from weft_mpesa.finance import service

        name = self.entry.name
        frappe.db.set_value(
            "Weft Posting", self.key, dict(entry=None, status="Needs review", customer=None)
        )
        counts = [
            frappe.db.count(kind) for kind in ("Payment Entry", "GL Entry", "Payment Ledger Entry")
        ]

        def request():
            return service.submit(
                "matching", "match-manual", self.key, dict(entry=name, reason="Posted manually")
            )

        result = request()
        posting.process(self.key)
        self.assertFalse(frappe.db.get_value("Weft Posting", self.key, "entry"))
        self.assertEqual(self.act(result, "Approve")["outcome"], name)
        self.assertEqual(request()["outcome"], name)
        self.assertEqual(
            counts,
            [
                frappe.db.count(kind)
                for kind in ("Payment Entry", "GL Entry", "Payment Ledger Entry")
            ],
        )

    def test_api(self):
        from frappe.permissions import add_permission

        from weft_mpesa.api.v1 import finance
        from weft_mpesa.finance import desk

        from .fixtures import operator

        role = frappe.get_doc(
            doctype="Role", role_name="Test Finance Reader", desk_access=1
        ).insert()
        for kind in (
            "Company",
            "Customer",
            "Payment Entry",
            "Weft Verified Receipt",
            "Weft Posting",
            "Weft Refund Request",
            "Weft M-Pesa Account",
            "Weft Company Settings",
        ):
            add_permission(kind, role.name)
            self.addCleanup(frappe.clear_cache, doctype=kind)
        user = operator("integration", role=role.name, scope=self.company)
        proof = self.proof()
        grant = frappe.get_doc(
            doctype="Weft Payment Access",
            actor=user.name,
            company=self.company.name,
            account=self.bill.name,
            enabled=1,
            can_finance=1,
            identity_type="Integration",
            lookback_minutes=30,
        ).insert()
        frappe.set_user(user.name)
        self.assertNotIn("Accounts Manager", frappe.get_roles())
        self.assertFalse(frappe.has_permission("Payment Entry", "create"))
        result = finance.request_refund(
            self.key, "50", "254700000001", proof, "Credit", "api-request"
        )
        self.assertNotIn("destination", result)
        with self.assertRaises(frappe.PermissionError):
            desk.transition("refund", result["request_id"], result["revision"], "Approve", {})
        frappe.set_user("Administrator")
        frappe.db.set_value(grant.doctype, grant.name, "enabled", 0)
        frappe.set_user(user.name)
        with self.assertRaises(frappe.PermissionError):
            finance.status("refund", result["request_id"])

    def test_conflict(self):
        from weft_mpesa.finance import service

        from .fixtures import operator

        proof = self.proof()
        frappe.db.set_value(self.settings.doctype, self.settings.name, "manual_verification", 1)
        refund = self.refund(proof)
        self.act(refund, "Approve")
        rev = service.submit(
            "reversal",
            "reverse-first",
            "",
            dict(
                account=self.bill.name,
                original="FINPAY1",
                code="REV1",
                event_date=today(),
                amount="700",
                reason="Provider reversal",
            ),
        )
        frappe.set_user(operator("reviewer", scope=self.company).name)
        self.assertTrue(
            self.act(
                rev,
                "Verify",
                proof=proof,
                original="FINPAY1",
                code="REV1",
                shortcode=self.bill.shortcode,
                event_date=today(),
                amount="700",
                kind="Weft Reversal",
            )["suspended"]
        )
        with self.assertRaises(frappe.ValidationError):
            self.act(refund, "Start execution", recipient="254700000001")
        with self.assertRaises(frappe.ValidationError):
            self.act(rev, "Resolve conflict", proof=proof, reason="Unrelated", correction="invalid")
        self.act(rev, "Resolve conflict", proof=proof, reason="Confirmed unexecuted")
        self.assertTrue(service.status("refund", refund["request_id"])["suspended"])
        with self.assertRaises(frappe.PermissionError):
            self.act(rev, "Approve")
        frappe.set_user("Administrator")
        self.assertEqual(self.act(rev, "Approve")["status"], "Completed")
        self.assertEqual(service.status("refund", refund["request_id"])["status"], "Cancelled")

    def test_accounting_failure_retains_proof(self):
        from unittest.mock import patch

        from weft_mpesa.finance import service

        from .fixtures import operator

        proof = self.proof()
        frappe.db.set_value(self.settings.doctype, self.settings.name, "manual_verification", 1)
        checker = operator("retry", scope=self.company)
        result = self.refund(proof)
        self.act(result, "Approve")
        frappe.set_user(checker.name)
        self.act(result, "Confirm recipient", number="254700000001", proof=proof)
        frappe.set_user("Administrator")
        self.act(result, "Start execution", recipient="254700000001")
        self.act(result, "Report transfer", code="RETRY1", event_date=today())
        frappe.set_user(checker.name)
        original = accounting.pay

        def interrupted(*args):
            original(*args)
            raise RuntimeError

        with patch.object(accounting, "pay", side_effect=interrupted):
            retry = self.act(
                result,
                "Verify",
                proof=proof,
                original="FINPAY1",
                code="RETRY1",
                shortcode=self.bill.shortcode,
                event_date=today(),
                amount="120",
                kind="Weft Refund Request",
                recipient="254700000001",
                payer="254700000001",
            )
        self.assertEqual((retry["verification"], retry["status"]), ("Verified", "Accounting retry"))
        self.assertEqual(self.entry.reload().unallocated_amount, 200)
        from datetime import timedelta

        from frappe.utils import now_datetime

        from weft_mpesa.finance import recovery

        with (
            patch.object(
                recovery, "now_datetime", return_value=now_datetime() + timedelta(hours=1)
            ),
            patch.object(recovery, "get_queue") as queue,
        ):
            queue.return_value.fetch_job.return_value = None
            recovery.dispatch()
            job = queue.return_value.enqueue_call.call_args.kwargs["kwargs"]
            self.assertEqual(job["user"], checker.name)
            frappe.set_user("Administrator")
            recovery.retry(**job["kwargs"])
            self.assertEqual(
                service.status("refund", result["request_id"])["status"], "Accounting retry"
            )
            frappe.set_user(checker.name)
            recovery.retry(**job["kwargs"])
            recovery.retry(**job["kwargs"])
        self.assertEqual(service.status("refund", result["request_id"])["status"], "Completed")
        with self.assertRaises(frappe.PermissionError):
            self.act(result, "Retry accounting")
        self.assertEqual(frappe.db.count("Payment Entry", dict(reference_no="RETRY1")), 1)
        self.assertEqual(service.status("refund", result["request_id"])["status"], "Completed")

    def test_pinned_independent_template(self):
        from weft_mpesa.finance import desk

        from .fixtures import operator

        template = desk.template(self.settings.name, "refund")
        frappe.db.set_value(
            self.settings.doctype,
            self.settings.name,
            dict(refund_template=template, refund_approval="Maker-checker"),
        )
        request = self.refund(self.proof())
        self.act(request, "Request approval")
        frappe.db.set_value(
            self.settings.doctype,
            self.settings.name,
            dict(refund_template=None, refund_approval="Single approver"),
        )
        with self.assertRaises(frappe.PermissionError):
            self.act(request, "Approve")
        frappe.set_user(operator("checker", scope=self.company).name)
        self.assertEqual(self.act(request, "Approve")["status"], "Approved")

    def test_stale_review_and_raw_edit(self):
        from weft_mpesa.finance import service

        proof = self.proof()
        result = self.refund(proof)
        doc = frappe.get_doc("Weft Refund Request", result["request_id"])
        doc.amount_kes = 150
        with self.assertRaises(frappe.PermissionError):
            doc.save()
        self.act(result, "Decline")
        with self.assertRaises(frappe.ValidationError):
            service.act("refund", doc.name, result["revision"], "Approve", {})
        self.assertFalse(frappe.db.get_value("Weft Refund Request", doc.name, "reserved"))

    def test_split_and_stale_allocation(self):
        from weft_mpesa.finance import service

        other = frappe.copy_doc(self.invoice).insert()
        other.reload().submit()
        payload = dict(
            revision=str(self.entry.modified),
            targets={self.invoice.name: "350", other.name: "200"},
            reason="Split",
        )
        result = service.submit("reallocation", "split-alloc", self.key, payload)
        self.act(result, "Approve")
        self.assertEqual(
            (
                self.invoice.reload().outstanding_amount,
                other.reload().outstanding_amount,
                self.entry.reload().unallocated_amount,
            ),
            (150, 300, 150),
        )
        payload.update(
            revision=str(self.entry.modified), targets={self.invoice.name: "400", other.name: "100"}
        )
        result = service.submit("reallocation", "split-again", self.key, payload)
        accounting.reallocate(
            self.entry, {self.invoice.name: Decimal(300), other.name: Decimal(200)}
        )
        frappe.db.savepoint("stale")
        with self.assertRaises(frappe.ValidationError):
            self.act(result, "Approve")
        frappe.db.rollback(save_point="stale")
        self.assertEqual(self.invoice.reload().outstanding_amount, 200)

    def test_destination_and_failed_execution(self):
        from weft_mpesa.finance import service

        from .fixtures import operator

        proof = self.proof()
        values = dict(
            amount="120",
            destination="254700000002",
            alternate=1,
            reason="Verified alternate",
            evidence=proof,
        )
        with self.assertRaises(frappe.ValidationError):
            service.submit("refund", "exception-1", self.key, values)
        frappe.db.set_value(
            self.settings.doctype,
            self.settings.name,
            dict(alternate_destination=1, manual_verification=1),
        )
        result = service.submit("refund", "exception-2", self.key, values)
        with self.assertRaises(frappe.PermissionError):
            self.act(result, "Approve")
        checker = operator("exception", scope=self.company)
        frappe.set_user(checker.name)
        self.act(result, "Approve")
        self.act(result, "Confirm recipient", number=values["destination"], proof=proof)
        frappe.set_user("Administrator")
        with self.assertRaises(frappe.ValidationError):
            self.act(result, "Start execution", recipient="254700000003")
        self.act(result, "Start execution", recipient=values["destination"])
        with self.assertRaises(frappe.ValidationError):
            self.act(result, "Cancel request")
        frappe.set_user(checker.name)
        result = self.act(
            result,
            "Confirm failed transfer",
            proof=proof,
            reason="Portal reports failure",
            confirmation="FAILED",
        )
        self.assertEqual(result["status"], "Failed")
        self.assertFalse(
            frappe.db.get_value("Weft Refund Request", result["request_id"], "reserved")
        )
        self.assertEqual(self.entry.reload().unallocated_amount, 200)

    def test_conflicting_proof_and_duplicate_code(self):
        from weft_mpesa.finance import service

        from .fixtures import operator

        proof = self.proof()
        report = dict(
            account=self.bill.name,
            original="FINPAY1",
            code="EXTREV1",
            event_date=today(),
            amount="700",
            reason="Reversal",
        )
        result = service.submit("reversal", "external-01", "", report)
        with self.assertRaises(frappe.ValidationError):
            service.submit("reversal", "external-02", "", report)
        frappe.db.set_value(self.settings.doctype, self.settings.name, "manual_verification", 1)
        frappe.set_user(operator("checkproof", scope=self.company).name)
        result = self.act(
            result,
            "Verify",
            proof=proof,
            original="FINPAY1",
            code="EXTREV1",
            shortcode=self.bill.shortcode,
            event_date=today(),
            amount="500",
            kind="Weft Reversal",
        )
        self.assertEqual(result["verification"], "Conflict")
        with self.assertRaises(frappe.ValidationError):
            self.act(result, "Approve")
        self.assertEqual(self.invoice.reload().outstanding_amount, 0)
        self.assertEqual(frappe.db.count("Payment Entry", dict(reference_no="EXTREV1")), 0)

    def test_queue_query_cost(self):
        from unittest.mock import patch

        from weft_mpesa.finance import desk

        def measure():
            with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as queries:
                rows = desk.queue(dict(company=self.company.name))
                return len(rows), queries.call_count

        proof = self.proof()
        self.assertEqual(desk.context("Payment Entry", self.entry.name)["receipt"], self.key)
        self.assertEqual(len(desk.queue(dict(search="FINPAY1"))), 1)
        self.assertEqual(len(desk.queue({})), 0)
        self.refund(proof, "refund-small", "1")
        self.assertEqual(desk.queue({})[0]["kind"], "Weft Refund Request")
        desk.queue(dict(company=self.company.name))
        count, small = measure()
        self.assertEqual(count, 1)
        for index in range(10):
            self.refund(proof, f"refund-larger-{index}", "1")
        count, large = measure()
        self.assertEqual(count, 11)
        self.assertLessEqual(large, small)
        selected = desk.queue(dict(search="FINPAY1", operation="refund"))
        self.assertEqual(len(selected), 11)
        self.assertEqual(desk.queue(dict(operation="refund"), {"refund": 7}), selected[7:])
        with self.assertRaises(frappe.ValidationError):
            desk.queue({}, {"refund": -1})

    def test_multi_stage(self):
        from weft_mpesa.finance import desk

        from .fixtures import operator

        first = operator("firstreview", scope=self.company)
        final = operator("finalreview", scope=self.company)
        template = desk.template(self.settings.name, "refund", "Multi-stage")
        preview = desk.preview_policy(
            self.settings.name, "refund", "Multi-stage", template, "Single approver"
        )
        self.assertEqual(len(preview["steps"]), 5)
        with self.assertRaises(frappe.ValidationError):
            desk.preview_policy(
                self.settings.name, "reversal", "Multi-stage", template, "Single approver"
            )
        self.settings.refund_approval = "Multi-stage"
        with self.assertRaisesRegex(frappe.ValidationError, "editable workflow"):
            self.settings.save()
        frappe.db.set_value(
            self.settings.doctype,
            self.settings.name,
            dict(refund_template=template, refund_approval="Multi-stage"),
        )
        request = self.refund(self.proof())
        self.act(request, "Request approval")
        frappe.set_user(first.name)
        self.act(request, "Recommend approval")
        with self.assertRaises(frappe.PermissionError):
            self.act(request, "Approve")
        frappe.set_user(final.name)
        self.assertEqual(self.act(request, "Approve")["status"], "Approved")

    def test_unrelated_proof(self):
        proof = self.proof()
        invoice = frappe.copy_doc(self.invoice).insert()
        frappe.db.set_value(
            "File", proof, dict(attached_to_doctype="Sales Invoice", attached_to_name=invoice.name)
        )
        with self.assertRaisesRegex(frappe.ValidationError, "this payment"):
            self.refund(proof)

    def test_dismiss_report(self):
        from weft_mpesa.finance import service

        from .fixtures import operator

        proof = self.proof()
        frappe.db.set_value(self.settings.doctype, self.settings.name, "manual_verification", 1)
        report = service.submit(
            "reversal",
            "mistaken-reversal",
            "",
            dict(
                account=self.bill.name,
                original="FINPAY1",
                code="MIST1",
                event_date=today(),
                amount="700",
                reason="Reported",
            ),
        )
        with self.assertRaises(frappe.ValidationError):
            self.act(report, "Dismiss report", proof=proof, reason="No event")
        frappe.set_user(operator("dismiss", scope=self.company).name)
        self.assertEqual(
            self.act(report, "Dismiss report", proof=proof, reason="No event")["status"], "Declined"
        )
        self.assertEqual(self.refund(proof)["status"], "Awaiting approval")
