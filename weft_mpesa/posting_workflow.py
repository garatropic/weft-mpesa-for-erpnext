"""Company-specific templates use native Workflow records without global activation."""

import json

import frappe
from frappe import _
from frappe.utils import now

from .configuration import COMPANY, authorized

POSTING = "Weft Posting"
START = "Weft Proposed"
CHECK = "Weft Pending Approval"
DONE = "Weft Approved"
DENIED = "Weft Declined"
ROLE = "Accounts Manager"


def has_active_workflow():
    return frappe.db.exists("Workflow", dict(document_type=POSTING, is_active=1))


def _admin(name):
    settings = authorized(COMPANY, name, lock=True)
    settings.check_permission("write")
    authorized("Company", settings.company)
    frappe.has_permission("Workflow", "create", throw=True)
    if settings.posting_template or has_active_workflow():
        frappe.throw(_("Review the existing workflow before adopting another template."))
    return settings


def _template(independent):
    stage = CHECK if independent else START
    return (
        [dict(state=START, action="Request approval", next_state=CHECK, allowed=ROLE)]
        if independent
        else []
    ) + [
        dict(
            state=stage,
            action=action,
            next_state=target,
            allowed=ROLE,
            allow_self_approval=int(not independent),
        )
        for action, target in [("Approve", DONE), ("Decline", DENIED)]
    ]


@frappe.whitelist(methods=["POST"])
def preview(name: str, independent: int = 0) -> list:
    _admin(name)
    return _template(bool(independent))


@frappe.whitelist(methods=["POST"])
def adopt(name: str, independent: int = 0) -> str:
    settings = _admin(name)
    rows = _template(bool(independent))
    template = create_template(f"Weft Posting {settings.name}", POSTING, rows)
    frappe.db.set_value(COMPANY, name, "posting_template", template.name)
    return template.name


def create_template(title, doctype, rows):
    states = list(dict.fromkeys([START] + [r["next_state"] for r in rows]))
    for kind, key, labels in [
        ("Workflow State", "workflow_state_name", states),
        ("Workflow Action Master", "workflow_action_name", [r["action"] for r in rows]),
    ]:
        for label in labels:
            if not frappe.db.exists(kind, label):
                frappe.get_doc({"doctype": kind, key: label}).insert()
    template = frappe.get_doc(
        doctype="Workflow",
        workflow_name=title,
        document_type=doctype,
        workflow_state_field="workflow_state",
        is_active=0,
        states=[dict(state=s, doc_status="0", allow_edit=ROLE) for s in states],
        transitions=rows,
    ).insert()
    return template


def snapshot(settings, operation="invoice"):
    mode = settings.get(operation + "_approval")
    if mode in ("Single approver", "Maker-checker"):
        return json.dumps(dict(version=settings.revision, steps=_template(mode == "Maker-checker")))
    mode = mode or settings.approval_policy
    if mode in ("Multi-stage", "Custom workflow") and not settings.posting_template:
        frappe.throw(_("Adopt the required workflow before reviewing payments."))
    if not settings.posting_template:
        return json.dumps(
            dict(
                version=settings.revision,
                steps=_template(settings.approval_policy == "Maker-checker"),
            )
        )
    return template_snapshot(settings.posting_template, POSTING, mode)


def template_snapshot(name, doctype, mode):
    # A scoped settings record owns this template. Never execute user-supplied conditions.
    workflow = frappe.get_doc("Workflow", name)
    if (
        workflow.document_type != doctype
        or workflow.is_active
        or any(r.condition for r in workflow.transitions)
        or any(r.update_field or str(r.doc_status) != "0" for r in workflow.states)
    ):
        frappe.throw(_("Use a company template with role-based draft stages only."))
    steps = [
        dict(
            state=r.state,
            action=r.action,
            next_state=r.next_state,
            allowed=r.allowed,
            allow_self_approval=r.allow_self_approval,
        )
        for r in workflow.transitions
    ]
    # Ambiguous transitions or an unreachable terminal stage would strand a receipt
    # with permanently pinned rules. Reject them before creating an approval.
    if not _valid_steps(steps):
        frappe.throw(
            _(
                "Check that each workflow stage can reach approval or decline and each action has one destination."
            )
        )
    if mode in ("Maker-checker", "Multi-stage"):
        # An adopted template may strengthen the company rule, never shorten it.
        if not _required_stages(steps, 3 if mode == "Multi-stage" else 2):
            frappe.throw(_("Add the required independent approval stages first."))
        for step in steps:
            step["allow_self_approval"] = 0
    return json.dumps(dict(template=workflow.name, version=str(workflow.modified), steps=steps))


def _required_stages(steps, minimum):
    """Check the shortest approval path, including shortcuts in a branching template."""
    current = {START}
    for depth in range(minimum - 1):
        current = {step["next_state"] for step in steps if step["state"] in current}
        if DONE in current or (depth == 0 and DENIED in current):
            return False
    return True


def _valid_steps(steps):
    states = {START}
    destinations = {}
    independent = any(not step.get("allow_self_approval", 1) for step in steps)
    for step in steps:
        origin, target = step["state"], step["next_state"]
        key = (origin, step["action"])
        if (
            origin in (DONE, DENIED)
            or target == START
            or (independent and origin == START and target in (DONE, DENIED))
            or destinations.setdefault(key, target) != target
        ):
            return False
        states.update((origin, target))
    reachable = {START}
    terminal = {DONE, DENIED}
    for _pass in states:
        for (origin, _action), target in destinations.items():
            if origin in reachable:
                reachable.add(target)
            if target in terminal:
                terminal.add(origin)
    return DONE in reachable and states <= reachable and states <= terminal


def available(doc):
    from .controls import individual

    if doc.status != "Awaiting approval":
        return []
    policy = json.loads(doc.policy_snapshot)
    steps = policy["steps"]
    roles = frappe.get_roles()
    independent = any(not step.get("allow_self_approval", 1) for step in steps)
    if independent and frappe.session.user in policy.get("reviewers", []):
        return []
    human = individual()
    eligible = [
        step
        for step in steps
        if step["state"] == doc.workflow_state
        and step["allowed"] in roles
        and (human or (step["state"] == START and step["next_state"] not in (DONE, DENIED)))
        and (
            not independent
            or (not doc.requested_by and step["next_state"] not in (DONE, DENIED))
            or (
                doc.requested_by
                and frappe.session.user
                not in (doc.requested_by, doc.get("proposed_by"), doc.get("actor"))
            )
        )
    ]
    return list({step["action"]: step for step in eligible}.values())


def reviewed(snapshot):
    data = json.loads(snapshot)
    data.setdefault("reviewers", []).append(frappe.session.user)
    return json.dumps(data)


def restart(snapshot):
    """Keep the pinned rules when a changed allocation needs a new decision."""
    if not snapshot:
        return None
    policy = json.loads(snapshot)
    policy.pop("reviewers", None)
    return json.dumps(policy)


def transition(doc, action):
    matches = [step for step in available(doc) if step["action"] == action]
    if len(matches) != 1:
        raise frappe.PermissionError
    stage = matches[0]["next_state"]
    frappe.db.set_value(
        doc.doctype,
        doc.name,
        dict(
            workflow_state=stage,
            policy_snapshot=reviewed(doc.policy_snapshot),
            requested_by=doc.requested_by or frappe.session.user,
            history=(doc.history or "") + f"{now()} · {frappe.session.user} · {action}\n",
            status="Declined" if stage == DENIED else "Awaiting approval",
        ),
    )
    return stage == DONE
