// Copyright (c) 2026, beeone contributors
// License: MIT. See LICENSE

frappe.ui.form.on("BeeOne Account", {
	refresh(frm) {
		frm.add_custom_button(__("Connect"), () => {
			const go = () =>
				frappe.xcall("frappe.beeone.subscription.connect").then((r) => {
					frappe.show_alert({ message: __("Subscription: {0}", [r.label]), indicator: r.state === "Active" ? "green" : "orange" });
					frm.reload_doc();
				});
			if (frm.is_dirty()) frm.save().then(go);
			else go();
		});
		render_cloud_plan(frm);
		frappe.xcall("frappe.beeone.subscription.sent_data").then((r) => {
			const esc = frappe.utils.escape_html;
			frm.get_field("sent_html").$wrapper.html(
				`<p class="text-muted small">${esc(__("Once a day, and only while the key is filled, the site sends this to {0}. Nothing else is sent.", [r.url]))}</p>` +
					`<pre class="small">${esc(JSON.stringify(r.body, null, 2))}</pre>`
			);
		});
	},
});

// BeeOne Cloud: the plan, its limits and what the site uses; another plan; the card, the invoices, the cancel (Creem)
function render_cloud_plan(frm) {
	const field = frm.get_field("cloud_html");
	const sub = frappe.boot.beeone_subscription || {};
	if (!sub.is_cloud) {
		frm.toggle_display("section_cloud", false);
		return;
	}
	const esc = frappe.utils.escape_html;
	const limit = (n) => (n ? String(n) : __("no limit"));
	field.$wrapper.html(`<p class="text-muted">${esc(__("Loading…"))}</p>`);
	frappe
		.xcall("frappe.beeone.subscription.cloud_plan")
		.then((info) => {
			const used = info.usage || {};
			let html = "";
			if (info.suspend_on) {
				html += `<div class="alert alert-warning">${esc(
					__("The payment did not go through. Update the card in «Payment and invoices» before {0}, otherwise the site will be suspended.", [frappe.datetime.str_to_user(info.suspend_on)])
				)}</div>`;
			}
			if (info.trial) {
				const text = info.trial.read_only
					? __("The trial period is over: the site is open for viewing only. Pay for a plan — your data is kept and you can work at once.")
					: __("Trial period without a card until {0}. Pay for a plan at any moment — the site stays the same.", [frappe.datetime.str_to_user(info.trial.ends_on)]);
				html += `<div class="alert alert-info">${esc(text)}</div>`;
			}
			html += `<p>${esc(__("The plans differ by the number of organizations and users; the accounting of a sole proprietor is in every plan, the larger plans add the full accounting."))}</p>`;
			html += `<p>${esc(__("Now used: organizations {0}, active users {1}.", [used.organizations ?? "—", used.users ?? "—"]))}</p>`;
			html += `<table class="table table-bordered"><thead><tr><th>${esc(__("Plan"))}</th><th>${esc(__("Price, € / month"))}</th><th>${esc(__("Organizations"))}</th><th>${esc(__("Users"))}</th><th></th></tr></thead><tbody>`;
			for (const p of info.plans || []) {
				// a free plan is never paid for: its row only shows that it is the current one
				const pay = info.can_pay && !p.free
					? `<button class="btn btn-xs btn-primary" data-pay="${esc(p.key || p.name)}">${esc(__("Pay"))}</button>`
					: "";
				const action = info.can_pay
					? (p.current ? `<b>${esc(__("Current plan"))}</b> ` : "") + pay
					: p.current
					? `<b>${esc(__("Current plan"))}</b>`
					: info.can_change
					? `<button class="btn btn-xs btn-default" data-plan="${esc(p.key || p.name)}" data-name="${esc(p.name)}">${esc(__("Switch"))}</button>`
					: "";
				html += `<tr><td>${esc(p.name)}</td><td>${esc(format_number(p.price, null, 0))}</td><td>${esc(limit(p.max_organizations))}</td><td>${esc(limit(p.max_users))}</td><td>${action}</td></tr>`;
			}
			html += `</tbody></table>`;
			if (info.period_end) html += `<p class="text-muted">${esc(__("Paid until {0}", [frappe.datetime.str_to_user(info.period_end)]))}</p>`;
			if (info.portal) html += `<button class="btn btn-sm btn-default bo-cloud-portal">${esc(__("Payment and invoices"))}</button>`;
			field.$wrapper.html(html);
			field.$wrapper.find("button[data-plan]").on("click", (e) => {
				const btn = e.currentTarget;
				frappe.confirm(
					__("Switch to the plan «{0}»? The difference of the price is charged (or refunded) at once.", [btn.dataset.name]),
					() =>
						frappe.xcall("frappe.beeone.subscription.change_cloud_plan", { plan: btn.dataset.plan }).then(() => {
							frappe.show_alert({ message: __("The plan is changed"), indicator: "green" });
							frm.reload_doc();
						})
				);
			});
			field.$wrapper.find("button[data-pay]").on("click", (e) =>
				frappe.xcall("frappe.beeone.subscription.pay_trial", { plan: e.currentTarget.dataset.pay }).then((url) => {
					if (url) window.location.href = url;
				})
			);
			field.$wrapper.find(".bo-cloud-portal").on("click", () =>
				frappe.xcall("frappe.beeone.subscription.cloud_billing_portal").then((url) => url && window.open(url, "_blank", "noopener"))
			);
		})
		.catch(() => field.$wrapper.html(`<p class="text-muted">${esc(__("The plan cannot be shown now: no connection with the BeeOne server."))}</p>`));
}
