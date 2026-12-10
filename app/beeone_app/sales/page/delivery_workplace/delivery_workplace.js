// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// The workplace «Відправки» (docs/доставка/робоче-місце-відправки.md): two tabs — «До відправки» (shipments without a waybill) and «ЕН».
// The page keeps no data: every action calls beeone_app.delivery.workplace and reloads the state.
frappe.pages["delivery-workplace"].on_page_load = function (wrapper) {
	const API = "beeone_app.delivery.workplace.";
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Відправки"), single_column: true });
	const root = $('<div class="hf-delivery"></div>').appendTo($(page.body));
	let state = {};
	let tab = "to_send";
	let quick = null;
	const selected = { to_send: new Set(), waybills: new Set() };
	const STATES = ["draft", "created", "in_transit", "arrived", "received", "refused", "returned", "cancelled"];
	const COLORS = { draft: "gray", created: "blue", in_transit: "blue", arrived: "orange", received: "green", refused: "red", returned: "orange", cancelled: "gray" };

	const filters = {
		organization: page.add_field({ fieldname: "organization", label: __("Організація"), fieldtype: "Link", options: "Organization", change: load }),
		date_from: page.add_field({ fieldname: "date_from", label: __("З"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -14), change: load }),
		date_to: page.add_field({ fieldname: "date_to", label: __("По"), fieldtype: "Date", default: frappe.datetime.get_today(), change: load }),
		number: page.add_field({ fieldname: "number", label: __("Номер НП"), fieldtype: "Data", change: load }),
		cod: page.add_field({ fieldname: "cod", label: __("Післяплата"), fieldtype: "Check", change: load }),
	};

	function args() {
		return {
			organization: filters.organization.get_value() || null, date_from: filters.date_from.get_value(), date_to: filters.date_to.get_value(),
			number: filters.number.get_value() || null, cod: filters.cod.get_value() ? 1 : 0, quick: quick,
		};
	}
	function call(method, data) {
		return frappe.call({ method: API + method, args: data, freeze: true }).then((r) => r.message);
	}
	function load() {
		return frappe.call({ method: API + "get_state", args: { args: args() } }).then((r) => {
			state = r.message || {};
			if (state.filters && !filters.organization.get_value()) filters.organization.set_value(state.filters.organization);
			render();
		});
	}
	function esc(v) { return frappe.utils.escape_html(v == null ? "" : String(v)); }
	function check_col(set, name) { return `<td><input type="checkbox" data-name="${esc(name)}" ${set.has(name) ? "checked" : ""}></td>`; }
	function table(heads, rows) {
		return `<table class="table table-bordered"><thead><tr><th></th>${heads.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table>`;
	}
	function render() {
		if (state.message) {
			root.html(`<div class="alert alert-warning">${esc(state.message)}</div>` +
				(state.configure ? `<button class="btn btn-primary btn-sm configure">${__("Налаштувати")}</button>` : ""));
			root.find(".configure").on("click", () => frappe.new_doc("Delivery Service Setting"));
			return;
		}
		const send = state.to_send || { rows: [], count: 0 }, ways = state.waybills || { rows: [], totals: {} };
		let html = state.warning ? `<div class="alert alert-warning">${esc(state.warning)}</div>` : "";
		html += `<ul class="nav nav-tabs"><li class="nav-item"><a class="nav-link ${tab === "to_send" ? "active" : ""}" data-tab="to_send">${__("До відправки")} (${send.count})</a></li>` +
			`<li class="nav-item"><a class="nav-link ${tab === "waybills" ? "active" : ""}" data-tab="waybills">${__("ЕН")} (${ways.rows.length})</a></li></ul>`;
		html += tab === "to_send" ? render_to_send(send) : render_waybills(ways);
		root.html(html);
		root.find("[data-tab]").on("click", function () { tab = $(this).data("tab"); render(); });
		root.find("input[type=checkbox][data-name]").on("change", function () {
			const set = selected[tab];
			this.checked ? set.add($(this).data("name")) : set.delete($(this).data("name"));
		});
		bind_actions();
	}
	function render_to_send(send) {
		const rows = send.rows.map((r) => `<tr class="${r.missing_data ? "text-danger" : r.no_weight ? "text-warning" : ""}">${check_col(selected.to_send, r.shipment)}` +
			`<td>${esc(r.number)}</td><td>${esc(r.date)}</td><td>${esc(r.counterparty)}</td><td>${esc(r.recipient)} ${esc(r.phone)}</td><td>${esc(r.city || "—")}</td><td>${esc(r.warehouse || "—")}</td>` +
			`<td>${format_currency(r.amount)}</td><td>${r.cod ? __("Так") + " " + format_currency(r.cod_amount) : ""}</td><td>${esc(r.weight)}</td><td>${esc(r.customer_order || "")}</td></tr>`);
		return `<div class="mb-2"><button class="btn btn-primary btn-sm" data-act="create">${__("Створити ЕН")}</button> ` +
			`<button class="btn btn-default btn-sm" data-act="drafts">${__("Створити чернетки")}</button> ` +
			`<button class="btn btn-default btn-sm" data-act="no_delivery">${__("Не потребує доставки")}</button></div>` +
			table([__("Номер"), __("Дата"), __("Контрагент"), __("Одержувач"), __("Місто"), __("Відділення"), __("Сума"), __("Післяплата"), __("Вага, кг"), __("Замовлення")], rows);
	}
	function render_waybills(ways) {
		const rows = ways.rows.map((r) => `<tr class="${r.stuck ? "text-danger" : ""}">${check_col(selected.waybills, r.name)}` +
			`<td><a href="/app/express-waybill/${encodeURIComponent(r.name)}">${esc(r.number || r.name)}</a></td><td>${esc(r.posting_date)}</td>` +
			`<td><span class="indicator-pill ${COLORS[r.state]}">${esc(__(frappe.model.unscrub(r.state)))}</span></td><td>${esc(r.provider_status_code || "")} ${esc(r.provider_status_text || "")}</td>` +
			`<td>${esc(r.recipient)}</td><td>${esc(r.city || "")}</td><td>${esc(r.warehouse || "")}</td><td>${r.cod_enabled ? format_currency(r.cod_amount) : ""}</td>` +
			`<td>${format_currency(r.actual_cost || r.estimated_cost)}</td><td>${esc(r.scheduled_delivery_date || "")}</td><td>${r.days_at_warehouse == null ? "" : esc(r.days_at_warehouse)}</td><td>${esc(r.registry || "")}</td></tr>`);
		const t = ways.totals || {};
		const quick_btn = (key, label) => `<button class="btn btn-xs ${quick === key ? "btn-primary" : "btn-default"}" data-quick="${key}">${label}</button> `;
		return `<div class="mb-2">${quick_btn("stuck", __("Зависли у відділенні"))}${quick_btn("refused", __("Відмова"))}${quick_btn("unpaid_cod", __("Не оплачені післяплатою"))}${quick_btn("no_registry", __("Без реєстру"))}</div>` +
			`<div class="mb-2"><button class="btn btn-primary btn-sm" data-act="label_a4">${__("Друк A4")}</button> <button class="btn btn-default btn-sm" data-act="label_100">${__("Наклейка 100×100")}</button> ` +
			`<button class="btn btn-default btn-sm" data-act="registry">${__("Сформувати реєстр")}</button> <button class="btn btn-default btn-sm" data-act="refresh">${__("Оновити статуси")}</button> ` +
			`<button class="btn btn-default btn-sm" data-act="cancel">${__("Скасувати в НП")}</button> <button class="btn btn-default btn-sm" data-act="return">${__("Створити повернення від покупця")}</button> ` +
			`<button class="btn btn-default btn-sm" data-act="copy">${__("Копіювати ЕН")}</button></div>` +
			table([__("Номер НП"), __("Дата"), __("Стан"), __("Статус НП"), __("Одержувач"), __("Місто"), __("Відділення"), __("Післяплата"), __("Вартість"), __("Дата доставки"), __("Днів у відділенні"), __("Реєстр")], rows) +
			`<div class="text-muted">${__("ЕН")}: ${t.count || 0}; ${__("Вартість")}: ${format_currency(t.estimated || 0)}; ${__("Післяплата до отримання")}: ${format_currency(t.cod_pending || 0)}; ${__("Післяплата в дорозі")}: ${format_currency(t.cod_in_transit || 0)}</div>`;
	}
	function show_results(r, title) {
		const rows = (r.rows || []).map((x) => `<tr><td>${esc(x.shipment || x.waybill)}</td><td>${x.ok ? __("Створено") + " " + esc(x.number || "") : esc(x.reason || x.message || "")}</td></tr>`).join("");
		frappe.msgprint({ title: title, message: `<div>${__("Створено")} ${r.created != null ? r.created : r.done}, ${__("не створено")} ${r.failed}</div><table class="table table-bordered"><tbody>${rows}</tbody></table>`, wide: true });
	}
	function bind_actions() {
		root.find("[data-quick]").on("click", function () { quick = quick === $(this).data("quick") ? null : $(this).data("quick"); load(); });
		root.find("[data-act]").on("click", function () {
			const act = $(this).data("act");
			const names = Array.from(selected[tab]);
			if (!names.length && act !== "refresh") return frappe.msgprint(__("Виділіть рядки"));
			const done = (r, title) => { show_results(r, title); selected[tab].clear(); load(); };
			if (act === "create" || act === "drafts") {
				const cod = (state.to_send.rows || []).filter((x) => x.cod && selected.to_send.has(x.shipment)).map((x) => x.shipment);
				call("bulk_create", { shipments: names, as_drafts: act === "drafts" ? 1 : 0, cod: cod }).then((r) => done(r, __("Створення ЕН")));
			} else if (act === "no_delivery") call("mark_no_delivery", { shipments: names }).then(load);
			else if (act === "label_a4" || act === "label_100") {
				call("label_url", { names: names, fmt: act === "label_a4" ? "a4" : "100x100" }).then((r) => r.urls.forEach((u) => window.open(u)));
			} else if (act === "registry") call("build_registry", { names: names }).then((r) => { frappe.show_alert(r.ok ? __("Реєстр сформовано") : r.message); load(); });
			else if (act === "refresh") call("refresh_statuses", { names: names, args: args() }).then((r) => { frappe.show_alert(__("Перевірено {0}, змінено {1}", [r.checked, r.changed])); load(); });
			else if (act === "cancel") frappe.confirm(__("Скасувати {0} ЕН у Новій Пошті?", [names.length]), () => call("cancel_in_provider", { names: names }).then((r) => done(r, __("Скасування"))));
			else if (act === "return") call("create_customer_returns", { names: names }).then((r) => done(r, __("Повернення від покупця")));
			else if (act === "copy") call("copy_waybills", { names: names }).then(load);
		});
	}
	load();
};
