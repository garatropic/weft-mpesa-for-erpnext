// Sensitive settings diff confirmation and pending maker-checker review dialogs for Company Settings and M-Pesa Account.
(() => {
	if (frappe.weft_settings_review) return;
	frappe.weft_settings_review = true;

	function reviewTable(frm, values, changes) {
		const table = $("<table class='table table-bordered'>");
		const header = $("<tr>").appendTo($("<thead>").appendTo(table));
		for (const text of [__("Setting"), __("Current"), __("Proposed")]) {
			$("<th>").text(text).appendTo(header);
		}
		const body = $("<tbody>").appendTo(table);
		for (const [key, next] of Object.entries(changes)) {
			const df = frm.fields_dict[key].df;
			const display = (value) =>
				df.fieldtype === "Check" ? (value === "1" ? __("Yes") : __("No")) : value || __("Default");
			const row = $("<tr>").appendTo(body);
			for (const text of [__(df.label), display(values[key]), display(next)]) {
				$("<td>").css("overflow-wrap", "anywhere").text(text).appendTo(row);
			}
		}
		return table.css("table-layout", "fixed");
	}

	function confirmChanges(frm) {
		delete frm.doc.reviewed_changes;
		const review = frm.doc.__onload?.settings_review;
		if (!review || frm.is_new()) return;
		const changes = {};
		for (const [key, before] of Object.entries(review.values)) {
			const value =
				frm.fields_dict[key].df.fieldtype === "Check"
					? String(Number(frm.doc[key] || 0))
					: String(frm.doc[key] || "");
			if (before !== value && !(key === "paused" && value === "1")) changes[key] = value;
		}
		if (!Object.keys(changes).length) return;
		if (review.pending) {
			frappe.validated = false;
			return frappe.msgprint(__("Resolve the pending review before submitting another change."));
		}
		const policy = "activation_approval" in changes ? review.activation_policy : review.policy;
		const single = policy === "Single approver";
		return new Promise((resolve) => {
			let confirmed = false;
			const dialog = new frappe.ui.Dialog({
				title: __("Review sensitive changes"),
				fields: [{ fieldtype: "HTML", fieldname: "summary" }],
				primary_action_label: single ? __("Confirm and save") : __("Request approval"),
				primary_action() {
					confirmed = true;
					frm.doc.reviewed_changes = { changes, revision: review.revision, document: frm.doc.revision };
					dialog.hide();
				},
				secondary_action_label: __("Cancel"),
				secondary_action: () => dialog.hide(),
				onhide() {
					if (!confirmed) frappe.validated = false;
					resolve();
				},
			});
			const summary = dialog.fields_dict.summary.$wrapper;
			$("<p>")
				.text(__("{0} · {1}", [frm.doc.company, frm.doc.environment]))
				.appendTo(summary);
			summary.append(reviewTable(frm, review.values, changes));
			if (!single) {
				$("<p>")
					.text(
						policy === "Multi-stage"
							? __("Two other managers must approve these changes. Other edits take effect on save.")
							: __("Another manager must approve these changes. Other edits take effect on save."),
					)
					.appendTo(summary);
			}
			dialog.show();
		});
	}

	function showPending(frm) {
		const review = frm.doc.__onload?.settings_review;
		const pending = review?.pending;
		if (!pending || frm.is_new()) return;
		frm.dashboard.set_headline_alert(
			__("Settings awaiting approval. Current values remain active."),
			"orange",
		);
		frm.add_custom_button(__("Review changes"), () => {
			if (frm.is_dirty()) return frappe.msgprint(__("Save or discard your edits before reviewing."));
			const maker = pending.maker === frappe.session.user;
			const canReview = !maker && !pending.reviewers.includes(frappe.session.user);
			const dialog = new frappe.ui.Dialog({
				title: __("Pending changes"),
				fields: [{ fieldtype: "HTML", fieldname: "summary" }],
			});
			const summary = dialog.fields_dict.summary.$wrapper;
			$("<p>")
				.text(__("Requested by {0}", [pending.maker]))
				.appendTo(summary);
			summary.append(reviewTable(frm, review.values, pending.changes));
			if (pending.reviewers.length)
				$("<p>")
					.text(__("Already approved by {0}", [pending.reviewers.join(", ")]))
					.appendTo(summary);
			async function submit(action) {
				await frappe.call({
					method: "weft_mpesa.settings_review.decide",
					type: "POST",
					freeze: true,
					args: { doctype: frm.doctype, name: frm.doc.name, revision: frm.doc.revision, action },
				});
				dialog.hide();
				await frm.reload_doc();
			}
			if (canReview && pending.actions) {
				for (const action of pending.actions) {
					$("<button type='button' class='btn btn-default mr-2'>").text(action).on("click",() => submit("workflow:" + action)).appendTo(summary);
				}
			} else if (canReview) dialog.set_primary_action(__("Approve changes"), () => submit("approve"));
			if (maker || (canReview && !pending.actions)) {
				dialog.set_secondary_action_label(maker ? __("Withdraw request") : __("Reject changes"));
				dialog.set_secondary_action(() => submit(maker ? "withdraw" : "reject"));
			}
			dialog.show();
		});
	}

	frappe.ui.form.on("Weft Company Settings", {
		setup(frm) {
			frm.set_query("default_paybill", () => ({
				filters: {
					company: frm.doc.company,
					environment: frm.doc.environment,
				},
			}));
		},
	});

	for (const doctype of ["Weft Company Settings", "Weft M-Pesa Account"]) {
		frappe.ui.form.on(doctype, { before_save: confirmChanges, refresh: showPending });
	}
})();

frappe.ui.form.on("Weft M-Pesa Account", {
	refresh(frm) {
		const conflict = frm.doc.__onload?.approval_conflicts;
		if (!conflict || !Object.keys(conflict.rules).length) return;
		const rules = Object.entries(conflict.rules)
			.map(([op, mode]) => op + " → " + mode)
			.join(", ");
		const message = __(
			"These operations are paused. Replace the account rule {0} with {1}?",
			[frm.doc.approval_policy, rules].map((x) => frappe.utils.escape_html(x)),
		);
		frm.set_intro(message, "orange");
		if (frappe.user.has_role("System Manager"))
			frm.add_custom_button(__("Confirm company rules"), () =>
				frappe.confirm(message, async () => {
					await frappe.call({
						method: "weft_mpesa.controls.acknowledge",
						type: "POST",
						args: { account: frm.doc.name, revision: frm.doc.revision, company_revision: conflict.revision },
					});
					await frm.reload_doc();
				}),
			);
	},
});
