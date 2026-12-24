"""Read-only order preview. Sending always reloads the locked order."""

from .configuration import effective
from .order_balance import capacity
from .stk_service import available


def options(order, grants, rows, settings):
    balance = capacity(order, lock=False)
    if not balance:
        return []
    result = []
    for bill in rows:
        if not available(order, bill, settings):
            continue
        policy = effective(settings, bill)
        maximum = min(int(balance.available), int(policy["max_kes"]))
        partial = policy["partial_payments"] == "Accept"
        result.append(
            dict(
                account=bill.name,
                account_type=bill.account_type,
                shortcode=bill.shortcode,
                environment=bill.environment,
                mode=bill.mode_of_payment,
                preferred=settings.default_paybill == bill.name,
                can_prompt=bool(
                    grants[bill.name].can_prompt
                    and maximum
                    and (partial or maximum == balance.available)
                ),
                maximum=maximum,
                partial=partial,
                unbilled=str(balance.unbilled),
                posted=str(balance.posted),
                reserved=str(balance.reserved),
            )
        )
    return result
