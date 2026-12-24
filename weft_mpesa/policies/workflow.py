"""Approval templates and graph validation without document access."""

START = "Weft Proposed"
CHECK = "Weft Pending Approval"
DONE = "Weft Approved"
DENIED = "Weft Declined"
ROLE = "Accounts Manager"


def template(independent: bool) -> list[dict]:
    """Generate default Weft approval workflow transitions for single or maker-checker mode."""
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


def required_stages(steps: list[dict], minimum: int) -> bool:
    """Check the shortest approval path, including shortcuts in a branching template."""
    current = {START}
    for depth in range(minimum - 1):
        current = {step["next_state"] for step in steps if step["state"] in current}
        if DONE in current or (depth == 0 and DENIED in current):
            return False
    return True


def valid_steps(steps: list[dict]) -> bool:
    """Verify workflow transitions are acyclic from start, deterministic and reach terminal states."""
    states = {START}
    destinations: dict[tuple[str, str], str] = {}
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
