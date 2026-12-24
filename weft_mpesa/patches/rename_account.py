"""Keep document IDs, callback paths, links and encrypted Password fields intact."""

import frappe
from frappe.utils.password import Auth

from weft_mpesa.configuration import BILL

OLD = "Weft Paybill"


def execute():
    if frappe.db.exists("DocType", OLD):
        if frappe.db.exists("DocType", BILL):
            raise RuntimeError("Both account types exist. Resolve the migration before continuing.")
        frappe.rename_doc("DocType", OLD, BILL, force=True)
    if frappe.db.exists("DocType", BILL):
        # Frappe renames document passwords by name, not their owning DocType.
        frappe.qb.update(Auth).set(Auth.doctype, BILL).where(Auth.doctype == OLD).run()
