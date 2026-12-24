"""Run after the rollback-based app suite on a disposable smoke site only."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

import frappe

from weft_mpesa import posting, posting_workflow
from weft_mpesa.daraja.evidence import Receipt, Verdict
from weft_mpesa.receipts import EVENT, RECEIPT, store_in_worker, verify_and_store
from weft_mpesa.tests.fixtures import company, mode, paybill, sales_document, settings

SITE = "weft-smoke.localhost"
CLAIM = Receipt("sandbox", "RACE1", "121212", Decimal("500.00"), "")
PROOF = Receipt("sandbox", "RACE1", "121212", Decimal("500"), "")


def connect():
    frappe.init(site=SITE)
    frappe.connect()
    if not frappe.conf.allow_tests or not frappe.db.exists("Company", "Weft Sample"):
        raise RuntimeError("Expected a synthetic smoke site")


def deliver(barrier):
    connect()
    try:

        def independent(*args):
            barrier.wait(timeout=30)
            return PROOF

        result = store_in_worker(CLAIM, lookup=independent)
        assert result.verdict == Verdict.VERIFIED
        return result.receipt
    finally:
        frappe.destroy()


def replay_queries():
    with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as queries:
        verify_and_store(CLAIM, lookup=lambda *_: PROOF)
        return queries.call_count


def post(args):
    barrier, key = args
    connect()
    try:
        barrier.wait(timeout=30)
        posting.post_in_worker(key)
        frappe.db.commit()
    finally:
        frappe.destroy()


def race_posting(owner):
    customer, invoice = sales_document(owner)
    invoice.submit()
    alias = frappe.get_doc(
        doctype="Weft Payment Reference",
        company=owner.name,
        customer=customer.name,
        invoice=invoice.name,
    ).insert()
    keys = []
    for i, amount in enumerate(["100", "300", "300"]):
        claim = replace(
            CLAIM,
            transaction=f"CONCURRENT{i}",
            amount=Decimal(amount),
            reference=alias.payment_reference,
        )
        keys.append(verify_and_store(claim, lookup=lambda *_, proof=claim: replace(proof)).receipt)
    frappe.db.commit()
    for pair in [(keys[0], keys[0]), (keys[1], keys[2])]:
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(post, [(barrier, key) for key in pair]))
    frappe.db.rollback()
    assert invoice.reload().outstanding_amount == 0, invoice.outstanding_amount
    entries = frappe.get_all(
        "Payment Entry",
        filters=dict(company=owner.name, docstatus=1),
        fields=["name", "unallocated_amount"],
    )
    assert len(entries) == 3 and sum(r.unallocated_amount for r in entries) == 200
    assert {frappe.db.get_value("Weft Posting", key, "entry") for key in keys} == {
        r.name for r in entries
    }
    race_refunds(max(entries, key=lambda row: row.unallocated_amount))
    print("Concurrent Payment Entries passed for shared receipt and shared invoice.")


def reserve_refund(args):
    from weft_mpesa.finance.service import submit

    barrier, receipt, proof, key = args
    connect()
    try:
        barrier.wait(timeout=30)
        # MariaDB can reject a racing snapshot on v16. Retry the whole
        # request in a fresh transaction with its original replay key.
        for attempt in range(3):
            try:
                submit(
                    "refund",
                    key,
                    receipt,
                    dict(
                        amount="150",
                        destination="254700000001",
                        evidence=proof,
                        reason="Overpayment",
                    ),
                )
                break
            except frappe.QueryDeadlockError:
                frappe.db.rollback()
                if attempt == 2:
                    raise
        frappe.db.commit()
        return True
    except frappe.ValidationError as error:
        frappe.db.rollback()
        if "Insufficient refundable credit" not in str(error):
            raise
        return False
    finally:
        frappe.destroy()


def race_refunds(entry):
    receipt = frappe.db.get_value("Weft Posting", dict(entry=entry.name), "receipt")
    proof = frappe.get_doc(
        doctype="File",
        file_name="race-proof.txt",
        content="Synthetic overpayment",
        is_private=1,
        attached_to_doctype="Payment Entry",
        attached_to_name=entry.name,
    ).insert()
    frappe.db.commit()
    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(
            pool.map(
                reserve_refund,
                [(barrier, receipt, proof.name, f"refund-race-{i}") for i in range(2)],
            )
        )
    frappe.db.rollback()
    assert sorted(outcomes) == [False, True]
    assert frappe.db.count("Weft Refund Request", dict(receipt=receipt, reserved=1)) == 1
    print("Concurrent refund reservation passed.")


def claim_fee(args):
    from weft_mpesa.finance.daily.service import submit

    barrier, account, day, revision, key = args
    connect()
    try:
        barrier.wait(timeout=30)
        for attempt in range(3):
            try:
                submit(account, "fees", day, key, revision, dict(codes=["RACEFEE"]))
                frappe.db.commit()
                return True
            except frappe.QueryDeadlockError:
                frappe.db.rollback()
                if attempt == 2:
                    raise
            except frappe.ValidationError as error:
                frappe.db.rollback()
                if "Activity changed" not in str(error):
                    raise
                return False
    finally:
        frappe.destroy()


def race_fees():
    from weft_mpesa.finance.daily.views import view
    from weft_mpesa.policies.reconciliation import HEADER
    from weft_mpesa.reconciliation import import_statement

    owner = company("FR")
    settings(owner)
    expense = frappe.db.get_value(
        "Account",
        dict(
            company=owner.name,
            is_group=0,
            root_type="Expense",
            account_type=["in", ["Expense Account", "Chargeable"]],
        ),
    )
    bill = paybill(owner, mode(owner), "128901", fee_account=expense, fee_center=owner.cost_center)
    day = frappe.utils.today()
    import_statement(bill.name, HEADER + f"\n128901,RACEFEE,{day},Fee,-5,")
    revision = view(bill.name, day)["revision"]
    frappe.db.commit()
    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                claim_fee,
                [(barrier, bill.name, day, revision, f"daily-race-{i}") for i in range(2)],
            )
        )
    frappe.db.rollback()
    assert sorted(results) == [False, True]
    assert frappe.db.count("Weft Fee Proposal", dict(account=bill.name)) == 1
    print("Concurrent daily fee claim passed.")


def send_order_prompt(args):
    from weft_mpesa.api.v1.stk import request

    barrier, order, account, key = args
    connect()
    try:
        barrier.wait(timeout=30)
        try:
            request("Sales Order", order, account, "0700000000", 400, key)
        except frappe.TimestampMismatchError:
            frappe.db.rollback()
            request("Sales Order", order, account, "0700000000", 400, key)
        frappe.db.commit()
        return True
    except frappe.ValidationError as error:
        frappe.db.rollback()
        if "existing STK request" not in str(error):
            raise
        return False
    finally:
        frappe.destroy()


def race_order_prompts():
    from weft_mpesa import stk_service
    from weft_mpesa.controls import ACCESS
    from weft_mpesa.daraja.express import Prompt

    owner = company("ORR")
    settings(owner, paused=0, payer_phone="Authorized override")
    bill = paybill(
        owner,
        mode(owner),
        "125477",
        passkey="sample",
        consumer_key="sample",
        consumer_secret="sample",
        callback_base_url="https://erp.example.org",
    )
    _, order = sales_document(owner, "Sales Order", "-RACE")
    order.submit()
    frappe.get_doc(
        dict(
            doctype=ACCESS,
            actor=frappe.session.user,
            company=owner.name,
            account=bill.name,
            can_view=1,
            can_prompt=1,
            allow_order=1,
            identity_type="Individual",
        )
    ).insert()
    frappe.db.commit()
    barrier = Barrier(2)
    with (
        patch.object(stk_service, "isolated", return_value=False),
        patch.object(
            stk_service, "destinations", return_value={"stk": "https://erp.example.org/stk"}
        ),
        patch("weft_mpesa.activation.active", return_value=True),
        patch.object(
            stk_service, "request_prompt", return_value=Prompt("Pending", "RACECHK", "RACEMID")
        ) as provider,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        results = list(
            pool.map(
                send_order_prompt,
                [(barrier, order.name, bill.name, f"order-race-{i}") for i in range(2)],
            )
        )
    frappe.db.rollback()
    assert sorted(results) == [False, True] and provider.call_count == 1
    assert frappe.db.count(stk_service.REQUEST, dict(sales_order=order.name)) == 1
    print("Concurrent order prompts passed.")


def workflow_fixture(settings_name):
    name = posting_workflow.adopt(settings_name, 1)
    template = frappe.get_doc("Workflow", name)
    template.transitions[0].allowed = "Accounts User"
    template.save()
    custom = frappe.copy_doc(template)
    custom.workflow_name = "Existing synthetic workflow"
    custom.is_active = 1
    custom.insert()
    frappe.db.commit()


def check_workflows():
    connect()
    try:
        name = frappe.db.get_value(
            "Weft Company Settings", {"company": "Weft Test RA"}, "posting_template"
        )
        template = frappe.get_doc("Workflow", name)
        assert not template.is_active and template.transitions[0].allowed == "Accounts User"
        assert frappe.db.get_value("Workflow", "Existing synthetic workflow", "is_active")
        print("Edited template and active custom workflow preserved.")
    finally:
        frappe.destroy()


def run():
    connect()
    try:
        before = frappe.db.count(RECEIPT)
        events = frappe.db.count(EVENT)
        owner = company("RA")
        conf = settings(owner)
        paybill(owner, mode(owner), CLAIM.shortcode)
        frappe.db.commit()
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(deliver, [barrier, barrier])
        assert first and first == second
        assert frappe.db.count(RECEIPT) == before + 1
        assert frappe.db.count(EVENT) == events + 1
        small = replay_queries()
        # A failure in a later transaction cannot erase committed evidence.
        frappe.db.rollback()
        assert frappe.db.exists(RECEIPT, first)
        for i in range(30):
            row = Receipt("sandbox", f"SYN{i}", CLAIM.shortcode, Decimal("1"), "")
            proof = Receipt("sandbox", f"SYN{i}", CLAIM.shortcode, Decimal("1"), "")
            verify_and_store(row, lookup=lambda *_, evidence=proof: evidence)
        large = replay_queries()
        print(f"Receipt race passed. Replay SQL calls at 1 and 31 receipts: {small}, {large}")
        assert large <= small
        frappe.db.rollback()
        race_posting(owner)
        race_fees()
        race_order_prompts()
        workflow_fixture(conf.name)
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    import sys

    check_workflows() if "--check-workflows" in sys.argv else run()
