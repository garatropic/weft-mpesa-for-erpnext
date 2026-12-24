"""Exercise daily review and native accounting with synthetic statement evidence."""

import unittest
from dataclasses import replace
from datetime import datetime
from decimal import Decimal

import frappe

from weft_mpesa import posting, reconciliation, reporting
from weft_mpesa.api.v1 import reconciliation as api
from weft_mpesa.controls import DAILY
from weft_mpesa.daraja.evidence import Receipt
from weft_mpesa.finance.daily import service, views
from weft_mpesa.policies.reconciliation import EAT, HEADER
from weft_mpesa.receipts import verify_and_store

from .fixtures import company, mode, paybill, sales_document, settings


class TestDailyFinance(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        owner = company("DG")
        self.config = settings(owner, approval_policy="Single approver")
        self.owner = owner
        self.bill = paybill(owner, mode(owner), code="127891")
        self.day = datetime.now(EAT).date().isoformat()
        self.account = self.bill.name

    def load(self, *lines):
        text = (
            HEADER
            + "\n"
            + "\n".join(
                f"{self.bill.shortcode},{code},{self.day},{kind},{amount},{ref}"
                for code, kind, amount, ref in lines
            )
        )
        return reconciliation.import_statement(self.account, text)

    def summary(self):
        return views.view(self.account, self.day)

    def propose(self, op, **params):
        return service.submit(
            self.account,
            op,
            self.day,
            op + "-daily-" + self.account,
            self.summary()["revision"],
            params,
        )["request_id"]

    def test_signoff(self):
        line = ("FEE10", "Fee", "-5", "")
        self.load(line)
        review = self.propose("daily")
        service.act("daily", review, 1, "Approve")
        self.load(line)
        self.assertEqual(self.summary()["signoff"], "Signed")
        self.load(("LATE", "Payment", "42", "A"))
        view = self.summary()
        self.assertEqual(view["signoff"], "Review required")
        self.assertEqual(view["counts"]["Missing receipt"], 1)
        with self.assertRaises(frappe.PermissionError):
            api.daily(self.account, self.day)
        with self.assertRaises(frappe.ValidationError):
            self.propose("daily", reason="investigating")

    def setup_ledger(self):
        parent = frappe.db.get_value(
            "Account", dict(company=self.owner.name, account_type="Bank", is_group=1)
        )
        bank = frappe.get_doc(
            doctype="Account",
            company=self.owner.name,
            account_name="Daily bank",
            parent_account=parent,
            account_type="Bank",
            account_currency="KES",
        ).insert()
        expense = frappe.db.get_value(
            "Account",
            dict(
                company=self.owner.name,
                root_type="Expense",
                is_group=0,
                account_type=["in", ["Expense Account", "Chargeable"]],
            ),
        )
        frappe.db.set_value(
            self.bill.doctype,
            self.account,
            dict(settlement_bank=bank.name, fee_account=expense, fee_center=self.owner.cost_center),
        )
        return bank.name

    def test_native_posting(self):
        bank = self.setup_ledger()
        buyer, invoice = sales_document(self.owner)
        invoice.submit()
        ref = (
            frappe.get_doc(
                doctype="Weft Payment Reference",
                company=self.owner.name,
                invoice=invoice.name,
                customer=buyer.name,
            )
            .insert()
            .payment_reference
        )
        claim = Receipt("sandbox", "DAY001", self.bill.shortcode, Decimal("500"), ref)
        key = verify_and_store(claim, lookup=lambda *_: replace(claim)).receipt
        posting.process(key)
        self.load(
            ("DAY001", "Payment", "500", ref),
            ("CHARGE1", "Fee", "-5", ""),
            ("SEND1", "Transfer", "-495", ""),
        )
        before = frappe.db.count("Payment Entry")
        self.assertEqual(Decimal(self.summary()["balance"]), 0)
        rev = self.summary()["revision"]
        proposal = self.propose(
            "settlement", transfer="SEND1", ledger=bank, receipts=["DAY001"], deductions=["CHARGE1"]
        )
        self.assertEqual(
            proposal,
            service.submit(
                self.account,
                "settlement",
                self.day,
                "settlement-daily-" + self.account,
                rev,
                dict(transfer="SEND1", ledger=bank, receipts=["DAY001"], deductions=["CHARGE1"]),
            )["request_id"],
        )
        entry = service.act("settlement", proposal, 1, "Approve")
        self.assertTrue(entry, frappe.get_doc(DAILY["settlement"], proposal).detail)
        self.assertEqual(service.act("settlement", proposal, 1, "Approve"), entry)
        self.assertEqual(frappe.db.count("Payment Entry"), before + 1)
        self.assertEqual(frappe.get_doc("Payment Entry", entry).payment_type, "Internal Transfer")
        self.assertEqual(views.state("settlement", proposal)["bank"]["state"], "Awaiting deposit")
        self.bank_allocations(bank, entry, proposal)
        fees = self.propose("fees", codes=["CHARGE1"])
        journal = service.act("fees", fees, 1, "Approve")
        self.assertTrue(journal, frappe.get_doc(DAILY["fees"], fees).detail)
        self.assertEqual(frappe.get_doc("Journal Entry", journal).total_debit, 5)
        self.assertEqual(service.act("fees", fees, 1, "Approve"), journal)
        for voucher, ledger, debit, credit in [
            (entry, bank, 495, 0),
            (entry, self.bill.collection_account, 0, 495),
            (journal, self.bill.reload().fee_account, 5, 0),
            (journal, self.bill.collection_account, 0, 5),
        ]:
            self.assertTrue(
                frappe.db.exists(
                    "GL Entry",
                    dict(
                        company=self.owner.name,
                        voucher_no=voucher,
                        account=ledger,
                        debit=debit,
                        credit=credit,
                        is_cancelled=0,
                    ),
                )
            )
        self.assertEqual(invoice.reload().outstanding_amount, 0)
        self.assertEqual(frappe.db.count("Weft Verified Receipt"), 1)
        self.assertEqual(Decimal(self.summary()["balance"]), 0)

    def bank_allocations(self, bank, entry, proposal):
        provider = frappe.get_doc(doctype="Bank", bank_name="Weft Test Bank").insert()
        account = frappe.get_doc(
            doctype="Bank Account",
            account_name="Weft Test",
            bank=provider.name,
            is_company_account=1,
            company=self.owner.name,
            account=bank,
        ).insert()

        def check_report(expected):
            records = reporting.data(
                4,
                dict(
                    company=self.owner.name,
                    account=self.account,
                    from_date=self.day,
                    to_date=self.day,
                ),
            )
            transfers = [r for r in records if r["kind"] == "Transfer"]
            self.assertEqual(len(transfers), 1)
            self.assertEqual(transfers[0]["voucher"], entry)
            self.assertEqual(transfers[0]["outstanding"], expected)
            self.assertEqual(transfers[0]["bank_allocated"], 495 - expected)

        for deposit, expected in [(300, 195), (195, 0)]:
            tx = frappe.get_doc(
                doctype="Bank Transaction",
                date=self.day,
                bank_account=account.name,
                company=self.owner.name,
                currency="KES",
                deposit=deposit,
                description="Synthetic deposit",
            ).insert()
            tx.submit()
            tx.add_payment_entries([dict(payment_doctype="Payment Entry", payment_name=entry)])
            tx.save()
            result = views.state("settlement", proposal)["bank"]
            self.assertEqual(Decimal(result["outstanding"]), expected)
            check_report(expected)
        tx.cancel()
        check_report(195)
        self.assertEqual(Decimal(views.state("settlement", proposal)["bank"]["outstanding"]), 195)

    def test_gate_and_recovery(self):
        self.setup_ledger()
        frappe.db.set_value(self.config.doctype, self.config.name, dict(fees_gate=1, fees_manual=1))
        self.load(("F1", "Fee", "-5", ""))
        fee = self.propose("fees", codes=["F1"])
        service.act("fees", fee, 1, "Approve")
        doc = frappe.get_doc(DAILY["fees"], fee)
        self.assertEqual(doc.status, "Approved")
        service.act("fees", fee, doc.revision, "Post")
        self.assertIn("sign", doc.reload().detail)
        review = self.propose("daily")
        service.act("daily", review, 1, "Approve")
        from unittest.mock import patch

        with patch("weft_mpesa.finance.daily.ledger.charge", side_effect=frappe.ValidationError):
            service.act("fees", fee, doc.reload().revision, "Post")
        self.assertEqual(doc.reload().status, "Accounting retry")
        self.assertTrue(service.act("fees", fee, doc.revision, "Retry accounting"))
        with self.assertRaises(frappe.ValidationError):
            service.submit(
                self.account,
                "fees",
                self.day,
                "different-key",
                self.summary()["revision"],
                dict(codes=["F1"]),
            )

    def test_external(self):
        from .fixtures import operator

        self.setup_ledger()
        self.load(("F2", "Fee", "-2", ""))
        user = operator("daily-integration", scope=self.owner)
        grant = frappe.get_doc(
            doctype="Weft Payment Access",
            company=self.owner.name,
            actor=user.name,
            account=self.account,
            enabled=1,
            read_daily=1,
            submit_daily=1,
            identity_type="Integration",
            lookback_minutes=30,
        ).insert()
        frappe.set_user(user.name)
        rev = api.daily(self.account, self.day)["revision"]
        result = api.propose_fees(self.account, self.day, "test-fee-api", rev, ["F2"])
        name = result["request_id"]
        self.assertEqual(api.status(self.account, "fees", name)["status"], "Awaiting approval")
        self.assertFalse(frappe.get_list(DAILY["fees"], filters=dict(name=name)))
        with self.assertRaises(frappe.PermissionError):
            frappe.get_doc(DAILY["fees"], name).check_permission("read")
        with self.assertRaises(frappe.PermissionError):
            service.act("fees", name, 1, "Approve")
        frappe.set_user("Administrator")
        service.act("fees", name, 1, "Decline")
        frappe.db.set_value(grant.doctype, grant.name, "enabled", 0)
        frappe.set_user(user.name)
        with self.assertRaises(frappe.PermissionError):
            api.status(self.account, "fees", name)

    def test_backfill_and_date_change(self):
        from frappe.utils import add_days

        from weft_mpesa.finance.daily.evidence import INDEX
        from weft_mpesa.patches.daily_activity import execute

        claim = Receipt("sandbox", "LATE1", self.bill.shortcode, Decimal("100"), "A")
        verify_and_store(claim, lookup=lambda *_: replace(claim))
        frappe.db.set_value(
            "Weft M-Pesa Transaction",
            dict(paybill=self.account, transaction_id="LATE1"),
            "first_seen",
            self.day + " 12:00:00",
        )
        self.assertEqual(self.summary()["provisional"], 1)
        old = add_days(self.day, -1)
        run = reconciliation.import_statement(
            self.account, HEADER + f"\n{self.bill.shortcode},LATE1,{old},Payment,100,A"
        )
        self.assertEqual(self.summary()["provisional"], 0)
        frappe.db.set_value(
            INDEX, dict(paybill=self.account), dict(day=None, run=None, environment=None)
        )
        execute()
        execute()
        item = views.view(self.account, old)["items"][0]
        self.assertEqual((item["run"], item["category"]), (run, "Matched"))

    def test_opening(self):
        file = frappe.get_doc(
            doctype="File",
            file_name="daily-opening.txt",
            content="Synthetic statement",
            is_private=1,
            attached_to_doctype=self.bill.doctype,
            attached_to_name=self.account,
        ).insert()
        name = self.propose("opening", proof=file.name, amount="0.00")
        service.act("opening", name, 1, "Approve")
        from frappe.utils import add_days

        reconciliation.import_statement(
            self.account, HEADER + f"\n{self.bill.shortcode},OLD1,{add_days(self.day, -1)},Fee,-12,"
        )
        self.assertEqual(Decimal(self.summary()["balance"]), 0)
        self.assertFalse(self.summary()["can_open"])

    def test_query_count(self):
        from unittest.mock import patch

        counts = []
        for n in (1, 100):
            self.load(*[(f"C{n}A{i}", "Payment", "50", "INV") for i in range(n)])
            self.summary()
            with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
                report = self.summary()
                counts.append(sql.call_count)
            self.assertEqual(len(report["items"]), 1 if n == 1 else 101)
        self.assertLessEqual(counts[1], counts[0])

    def test_approval_separation_and_late_fee(self):
        from .fixtures import operator

        self.setup_ledger()
        frappe.db.set_value(
            self.config.doctype,
            self.config.name,
            dict(fees_approval="Maker-checker", allow_exceptions=1),
        )
        self.load(
            ("ONE", "Fee", "-2", ""), ("TWO", "Fee", "-4", ""), ("UNVERIFIED", "Payment", "55", "")
        )
        review = self.propose("daily", reason="Waiting for verification")
        service.act("daily", review, 1, "Approve")
        fee = self.propose("fees", codes=["ONE"])
        service.act("fees", fee, 1, "Request approval")
        with self.assertRaises(frappe.ValidationError):
            service.act("fees", fee, 2, "Approve")
        self.load(("THREE", "Fee", "-6", ""))
        self.assertEqual(self.summary()["changes"], ["THREE"])
        user = operator("fee-checker", scope=self.owner)
        frappe.set_user(user.name)
        self.assertTrue(service.act("fees", fee, 2, "Approve"))
        self.assertEqual(
            {r["code"] for r in self.summary()["candidates"] if not r["claimed"]}, {"TWO", "THREE"}
        )

    def test_cancelled_charge_requires_investigation(self):
        self.setup_ledger()
        self.load(("FEE20", "Fee", "-3", ""))
        name = self.propose("fees", codes=["FEE20"])
        filters = dict(company=self.owner.name, account=self.account)
        self.assertEqual(reporting.data(4, filters), [])
        journal = service.act("fees", name, 1, "Approve")
        frappe.get_doc("Journal Entry", journal).cancel()
        self.assertIn("warning", views.state("fees", name))
        with self.assertRaises(frappe.ValidationError):
            reporting.data(4, filters)
        with self.assertRaises(frappe.ValidationError):
            service.act("fees", name, 1, "Approve")
        self.assertEqual(frappe.get_doc(DAILY["fees"], name).entry, journal)

    def test_late_activity_holds_approved_fee(self):
        self.setup_ledger()
        frappe.db.set_value(self.config.doctype, self.config.name, dict(fees_gate=1, fees_manual=1))
        self.load(("OLD01", "Fee", "-8", ""))
        service.act("daily", self.propose("daily"), 1, "Approve")
        name = self.propose("fees", codes=["OLD01"])
        service.act("fees", name, 1, "Approve")
        revision = self.summary()["revision"]
        self.load(("NEW01", "Fee", "-1", ""))
        with self.assertRaises(frappe.ValidationError):
            service.submit(
                self.account, "fees", self.day, "stale-fee", revision, dict(codes=["NEW01"])
            )
        service.act("fees", name, 2, "Post")
        fee = frappe.get_doc(DAILY["fees"], name)
        self.assertEqual(fee.status, "Approved")
        self.assertFalse(fee.entry)
        review = service.submit(
            self.account, "daily", self.day, "updated-day", self.summary()["revision"], {}
        )
        service.act("daily", review["request_id"], 1, "Approve")
        self.assertTrue(service.act("fees", name, fee.revision, "Post"))

    def test_settlement_gate_covers_unselected_prior_deductions(self):
        from frappe.utils import add_days

        bank = self.setup_ledger()
        yesterday = add_days(self.day, -1)
        self.load(("TRANSFER10", "Transfer", "-10", ""))
        reconciliation.import_statement(
            self.account, HEADER + f"\n{self.bill.shortcode},PRIOR1,{yesterday},Fee,-1,"
        )
        frappe.db.set_value(
            self.config.doctype, self.config.name, dict(settlement_gate=1, fees_gate=0)
        )
        service.act("daily", self.propose("daily"), 1, "Approve")
        name = self.propose("settlement", transfer="TRANSFER10", ledger=bank)
        service.act("settlement", name, 1, "Approve")
        proposal = frappe.get_doc(DAILY["settlement"], name)
        self.assertIn(yesterday, proposal.detail)
        self.assertFalse(proposal.entry)
        review = service.submit(
            self.account, "daily", yesterday, "prior-day", self.summary()["revision"], {}
        )
        service.act("daily", review["request_id"], 1, "Approve")
        service.act("settlement", name, proposal.revision, "Post")
        self.assertIn("collection balance", proposal.reload().detail)
        self.assertFalse(proposal.entry)
