$(() => {
	let timeout;
	function refresh() {
		if (document.hidden) return;
		const route = frappe.get_route();
		if (!route) return;
		const [page, kind, name] = route;
		if (page === "Form" && ["Sales Invoice", "Sales Order", "Payment Request"].includes(kind)) {
			const frm = window.cur_frm;
			if (
				frm?.doc?.name === name &&
				frm.doc.docstatus === 1 &&
				!frm.is_dirty() &&
				!document.querySelector(".modal.show")
			)
				frm.reload_doc();
		}
		if (["weft-analytics", "weft-operations"].includes(page)) {
			const wrapper = frappe.pages[page]?.wrapper;
			if (wrapper && !document.querySelector(".modal.show")) {
				wrapper.refresh_accounts?.();
				wrapper.refresh_analytics?.();
			}
		}
	}
	function queue() {
		if (timeout) return;
		timeout = setTimeout(() => {
			timeout = null;
			refresh();
		}, 800);
	}
	frappe.realtime.on("weft.payment.changed", queue);
	frappe.realtime.on("weft.stk.status_changed", queue);
	frappe.realtime.on("weft.refresh", queue);
	frappe.realtime.socket?.on("connect", queue);
	setInterval(() => {
		if (
			["weft-analytics", "weft-operations"].includes(frappe.get_route()?.[0]) &&
			!document.querySelector(".page-container:not(.hide) input:checked")
		)
			queue();
	}, 30000);
	document.addEventListener("visibilitychange", queue);
});
