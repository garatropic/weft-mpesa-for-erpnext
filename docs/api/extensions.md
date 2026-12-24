# Connect a companion app to payment posting

Use trusted, installed Frappe apps only. These are server hooks for Weft Payment Entry posting. They are not public HTTP endpoints. Test on a synthetic site first. An installed app has access to the site and must be reviewed before installation.

## Limit eligible payments

Register a list of dotted Python paths under `weft_payment_rules` in your app's `hooks.py`. Each function receives keyword arguments `company`, `customer`, `receipt` and `invoice`. The invoice can be absent. Use local data only. Do not write, commit or contact a provider.

```python
def restrict_payment(*, company, customer, receipt, invoice):
    if company == "Sample Trading" and not invoice:
        return None
    return {}
```

Return an empty dictionary to allow the existing proposal or supply a `cost_center` or `project` document name. The dimension must belong to the same company. Rejection, conflicting dimensions and unknown fields block posting. Changing the proposed dimensions requires a fresh review when approval applies. Rules cannot replace evidence, the amount or the destination account.

## Confirm a committed payment

Company and account settings control SMS, email and WhatsApp independently. They start off. A trusted app must implement the contact and delivery hooks. Each hook takes a list containing one dotted path.

| Hook | Contract |
| --- | --- |
| `weft_approved_contact` | Accept `company`, `customer`, `channel`. Return an approved address or number, `False` for opt-out or `None` when absent. Never use the payer's number as a fallback. |
| `weft_confirm_sms`, `weft_confirm_email`, `weft_confirm_whatsapp` | Accept `key`, `company`, `customer`, `receipt`, `entry` and `lookup`. Only a send includes `recipient` and `message`. |
| `weft_after_posting` | Run an optional post-commit action with the same identifiers and lookup flag, without message or contact details. |

Enable the scheduler and workers. The worker reads committed **Weft Posting** records. A KES 600 payment against a KES 1,000 invoice reports KES 400 remaining. Excess credit appears separately. No gateway is bundled.

Deduplicate each attempt by `key` across worker restarts. For `lookup=True`, query status only. Never send during lookup. Return `Delivered`, `Accepted`, `Failed` or `Unknown`. Return `Failed` only when non-delivery is certain. Use bounded timeouts and never log message content or recipients.

Check **Confirmation status** on Weft Posting. When SMS is off, the posting shows **SMS · Disabled** and no SMS is queued. Accepted and unknown attempts use the same key for status checks. Checks start after five minutes and back off to once an hour. A pending or approved customer correction stops further delivery. Review the original gateway status before contacting either customer. A confirmed failure permits a new attempt after five minutes, up to three attempts total. Investigate exhausted retries, missing adapters or unresolved status with the provider. An adapter failure cannot reverse the Payment Entry.
