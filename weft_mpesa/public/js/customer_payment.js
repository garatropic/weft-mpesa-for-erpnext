(() => {
	const card = document.querySelector("#weft-pay");
	if (!card) return;
	const token = location.hash.slice(1);
	const form = card.querySelector("form"),
		status = card.querySelector("[data-status]"),
		amount = form.elements.amount;
	let busy = false,
		attempt = crypto.randomUUID(),
		timer,
		previous;
	async function call(method, params = {}) {
		const response = await fetch("/api/method/weft_mpesa.payment_links." + method, {
			method: "POST",
			cache: "no-store",
			headers: { "Content-Type": "application/json", "X-Frappe-CSRF-Token": window.frappe?.csrf_token || "" },
			body: JSON.stringify({ token, ...params }),
		});
		if (!response.ok) throw new Error();
		return (await response.json()).message;
	}
	async function check() {
		if (busy || document.hidden) return;
		clearTimeout(timer);
		busy = true;
		try {
			const r = await call("status");
			const state = r.latest?.status;
			const waiting = state && !["Paid", "Verified", "Failed", "Rejected", "Cancelled"].includes(state);
			card.querySelector("[data-summary]").textContent =
				r.environment +
				" · " +
				__("Invoice balance") +
				" KES " +
				r.balance +
				" · " +
				__("Available to pay") +
				" KES " +
				r.available;
			status.textContent =
				state === "Verified"
					? __("Payment received. Waiting for posting.")
					: state === "Paid"
						? __("Payment posted.")
						: waiting
							? __("Checking the previous prompt. Please do not pay again.")
							: state
								? __(state)
								: __("Review the amount before you pay.");
			if (!waiting && state !== "Verified" && state !== "Paid") {
				if (!r.enabled) status.textContent = __("New prompts are currently paused.");
				else if (Number(r.available) === 0)
					status.textContent = __("No further payment is due on this link.");
				else if (!r.maximum) status.textContent = __("Contact the business to pay this balance.");
			}
			if (previous !== r.maximum) {
				amount.value = r.maximum;
				previous = r.maximum;
			}
			amount.max = r.maximum;
			amount.readOnly = !r.partial;
			form.hidden = waiting || !r.enabled || Number(amount.max) < 1;
			if (waiting || state === "Verified") timer = setTimeout(check, 5000);
			else if (!form.hidden) timer = setTimeout(check, 30000);
		} catch {
			form.hidden = true;
			status.textContent = __("Unable to check this link. Ask the business to confirm its status.");
		} finally {
			busy = false;
		}
	}
	form.onsubmit = async (e) => {
		e.preventDefault();
		if (busy) return;
		busy = true;
		form.hidden = true;
		clearTimeout(timer);
		status.textContent = __("Sending prompt…");
		try {
			await call("prompt", { amount: Number(amount.value), phone: form.elements.phone.value, attempt });
			attempt = crypto.randomUUID();
		} catch {
			status.textContent = __("Could not confirm the prompt. Check status before trying again.");
			busy = false;
			return;
		}
		busy = false;
		await check();
	};
	card.querySelector("[data-refresh]").onclick = check;
	document.addEventListener("visibilitychange", check);
	check();
})();
