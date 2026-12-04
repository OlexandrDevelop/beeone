{% include "beeone_app/retail/page/pos_workplace/pos_log_client.js" %}
{% include "beeone_app/retail/page/pos_workplace/pos_agent.js" %}
{% include "beeone_app/retail/page/pos_workplace/pos_payment.js" %}
{% include "beeone_app/retail/page/pos_workplace/pos_commands.js" %}
// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// The cashier workplace «як у супермаркеті» (docs/роздріб/робоче-місце-касира.md, ROZ-303…ROZ-305).
// The page keeps no data: every action calls beeone_app.retail.page.pos_workplace.pos_workplace and redraws the state.
frappe.pages["pos-workplace"].on_page_load = function (wrapper) {
	const API = "beeone_app.retail.page.pos_workplace.pos_workplace.";
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Робоче місце касира"), single_column: true });
	$(wrapper).find(".page-head").hide();
	const root = $('<div class="hf-pos"></div>').appendTo($(page.body));
	// pos_workplace.css is loaded by Page.load_assets.

	let state = {};
	let selected = null; // idx of the selected row
	let next_qty = null; // «×» / «*3»: the quantity of the next item
	let busy = false;
	let dialog_open = false;
	let agent_checked = false;
    let logger = null;
    function start_logger() {
        if (logger) return;
        logger = new beeone_app.POSLogClient(() => ({ pos_register: state.pos_register, shift: state.shift,
            document_type: state.receipt ? "POS Receipt" : null, document: state.receipt && state.receipt.name,
            versions: JSON.stringify((frappe.boot && frappe.boot.versions) || {}) }));
    }
    frappe.router.on("change", () => {
        if (frappe.get_route_str() === "pos-workplace") start_logger();
        else if (logger) { logger.close(); logger = null; }
    });

	const money = (v) => (Number(v) || 0).toLocaleString("uk-UA", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
	const qty_text = (v) => String(Number(v) || 0).replace(".", ",");
	const esc = (s) => frappe.utils.escape_html(String(s == null ? "" : s));
	// the cash program of the register (pos_agent.js): pairing with the register, its events in the journal of the session;
	// a scan of a COM scanner comes through its event channel
	beeone_app.pos_agent.configure({ pos_register: () => state.pos_register, logger: () => logger });
	beeone_app.pos_agent.on("scan", (e) => e.code && scans.push({ code: String(e.code), duration: 0, method: "com_scanner" }));
	// the payment dialog and the fiscalization (pos_payment.js, ROZ-304)
	const payment = new beeone_app.POSPayment({ api, state: () => state, logger: () => logger, money, esc, show, banner, load });
	// the shift, the service cash, the return and the commands of «Ще…» (pos_commands.js, ROZ-305)
	const commands = new beeone_app.POSCommands({ api, state: () => state, logger: () => logger, money, esc, qty_text, show, banner, load,
		page_state: () => ({ route: frappe.get_route_str(), pos_register: state.pos_register, shift: state.shift, shift_state: state.shift_state,
			receipt: state.receipt ? { name: state.receipt.name, status: state.receipt.status, total: state.receipt.total, rows: (state.receipt.rows || []).length } : null,
			dialog_open, modals: $(".modal.show .modal-title").map((i, el) => $(el).text()).get(), last_error, online: navigator.onLine,
			screen: [window.innerWidth, window.innerHeight] }) });

	// ------------------------------------------------------------ server

	function messages_of(r) {
		const out = [];
		try {
			for (const m of JSON.parse((r && r._server_messages) || "[]")) {
				const msg = typeof m === "string" ? JSON.parse(m) : m;
				// the platform has the global strip_html (no frappe.utils.strip_html)
				out.push(strip_html(String(msg.message || msg)));
			}
		} catch (e) {
			/* not a list of messages */
		}
		if (!out.length && r && r.exc_type) out.push(__("Не вдалося виконати дію. Повторіть ще раз."));
		return out;
	}

	// the methods that write their events of the journal on the server with the session of the page
	const SESSION_METHODS = ["scan", "search", "add_item", "set_qty", "remove_row", "pay", "confirm_fiscal", "set_discount", "clear_discount",
		"open_shift", "x_report", "close_shift", "cash_movement", "find_sale", "make_return", "receipt_copy", "open_drawer", "send_diagnostics", "logout",
		"confirm_open_shift", "confirm_x_report", "confirm_close_shift", "confirm_cash_movement", "confirm_return"];
	let last_error = null;

	function api(method, args) {
		busy = true;
		return new Promise((resolve, reject) => {
			frappe.call({
				method: API + method,
				args: SESSION_METHODS.includes(method)
                    ? { ...args, session_id: logger && logger.session_id } : (args || {}),
				silent: true,
				callback: (r) => {
					busy = false;
					const notes = messages_of(r);
					if (notes.length) banner(notes.join(" "), "info");
                    const events = { postpone: "cart.hold", resume: "cart.resume", cancel_receipt: "cart.cancel", set_client: "cart.card" };
                    if (logger && events[method]) logger.emit(events[method], {
                        receipt: args && args.receipt,
                        discount_card: args && args.kind === "card" ? args.name : undefined,
                    });
                    focus_scan();
					resolve(r.message);
				},
				error: (r) => {
					busy = false;
                    const message = messages_of(r).join(" ");
                    last_error = { method, message };
                    banner(message, "error");
                    focus_scan();
                    if (logger) logger.emit(method === "scan" && /Штрихкод .* не знайдено/.test(message)
                        ? "scan.not_found" : "doc.error", { code: method === "scan" ? args.code : undefined, message }, "error");
					reject(r);
				},
			});
		});
	}

	function load(register) {
		return api("get_state", { pos_register: register || state.pos_register || null }).then((s) => {
			state = s || {};
            start_logger();
			render();
			// «Апаратний РРО MG» or no fiscal device yet: the program is found and paired when the workplace opens (once), not
			// at the first receipt; it registers the device it found itself (docs «Автореєстрація пристрою»)
			if (!agent_checked && state.pos_register && (!state.fiscal_provider || state.fiscal_provider === "mg_helpmicro")) {
				agent_checked = true;
				beeone_app.pos_agent.connect().catch(() => null);
			}
		});
	}

	// ------------------------------------------------------------ drawing

	function render() {
		const r = state.receipt;
		const rows = (r && r.rows) || [];
		if (selected && !rows.some((x) => x.idx === selected)) selected = null;
		if (!selected && rows.length) selected = rows[rows.length - 1].idx;
		root.find(".hf-pos-screen").remove();
		const screen = $(`<div class="hf-pos-screen">
			<div class="hf-pos-top">
				<div><b>${esc(state.register_title || "—")}</b> · ${esc(state.cashier || "")}</div>
				<div>${state.shift ? `${__("Зміна")} ${esc(state.shift)} ${__("з")} ${esc(state.shift_opened_at || "")}` : `<span class="hf-pos-warn">${__("Зміну не відкрито")}</span>`}</div>
				<div><span class="hf-pos-dot ${state.online === false ? "off" : "on"}"></span>${state.online === false ? __("Офлайн") : __("Зв'язок є")}
					${state.pending_offline_count ? ` · ${__("Очікують відправки")}: ${state.pending_offline_count}` : ""}</div>
				<div class="hf-pos-clock"></div>
				<button class="btn btn-default hf-pos-exit">${__("Вийти")}</button>
			</div>
			<div class="hf-pos-banner" style="display:none"></div>
			<div class="hf-pos-main"></div>
		</div>`).appendTo(root);
		tick();
		show_banner();
		screen.find(".hf-pos-exit").on("click", () => commands.logout());
		const main = screen.find(".hf-pos-main");
		if (!state.shift) {
			main.html(`<div class="hf-pos-noshift">
				<div class="hf-pos-big">${__("Зміну не відкрито")}</div>
				<button class="btn btn-primary hf-pos-btn hf-pos-pay hf-pos-open">${__("Відкрити зміну")}</button></div>`);
			main.find(".hf-pos-open").on("click", () => commands.open_shift());
			return;
		}
		if (state.shift_state && state.shift_state !== "open") {
			main.html(`<div class="hf-pos-noshift"><div class="hf-pos-big">${__("Зміна закривається або з помилкою закриття")}</div>
				<button class="btn btn-primary hf-pos-btn hf-pos-close">${__("Закрити зміну")}</button></div>`);
			main.find(".hf-pos-close").on("click", () => commands.close_shift());
			return;
		}
		const lines = rows
			.map(
				(x, i) => `<tr data-idx="${x.idx}" class="${x.idx === selected ? "sel" : ""}">
				<td>${i + 1}</td><td class="name">${esc(x.item_name)}</td>
				<td class="num"><button class="btn btn-xs hf-pos-minus">−</button> ${qty_text(x.qty)} ${esc(x.uom || "")} <button class="btn btn-xs hf-pos-plus">+</button></td>
				<td class="num">${money(x.price)}</td><td class="num">${x.discount ? money(x.discount) : ""}</td>
				<td class="num"><b>${money(x.amount)}</b></td><td><button class="btn btn-xs hf-pos-del" title="${__("Видалити")}">✕</button></td></tr>`
			)
			.join("");
		main.html(`<div class="hf-pos-left">
				<div class="hf-pos-scanrow"><span class="hf-pos-qty">${next_qty ? "× " + qty_text(next_qty) : ""}</span>
					<input class="form-control hf-pos-scan" placeholder="${__("Скануйте штрихкод або введіть назву / артикул і Enter")}" autocomplete="off"></div>
				${r && (r.client || r.discount) ? `<div class="hf-pos-client">${r.client ? `👤 ${esc(r.client)}` : ""}${r.discount ? ` · ${__("знижка")} ${money(r.discount)} ₴` : ""}</div>` : ""}
				${r && r.status === "fiscal_error" ? `<div class="hf-pos-err">${esc(r.provider_message || __("Помилка фіскалізації"))} — ${__("натисніть «Оплата», щоб повторити")}</div>` : ""}
				<div class="hf-pos-cart"><table><thead><tr><th>№</th><th>${__("Товар")}</th><th class="num">${__("Кількість")}</th>
					<th class="num">${__("Ціна")}</th><th class="num">${__("Знижка")}</th><th class="num">${__("Сума")}</th><th></th></tr></thead>
					<tbody>${lines || `<tr><td colspan="7" class="hf-pos-empty">${__("Кошик порожній — скануйте товар")}</td></tr>`}</tbody></table></div>
				<div class="hf-pos-total"><span>${__("Позицій")}: ${rows.length}</span>
					<span>${__("До сплати")}: <b>${money(r ? r.total : 0)}</b> ₴</span></div>
			</div>
			<div class="hf-pos-right">
				<div class="hf-pos-keys">${["7", "8", "9", "4", "5", "6", "1", "2", "3", ",", "0", "⌫", "C", "×"]
					.map((k) => `<button class="btn btn-default hf-pos-key" data-k="${k}">${k}</button>`)
					.join("")}</div>
				<button class="btn hf-pos-btn hf-pos-pay" data-cmd="pay">${__("Оплата")} <small>F2</small></button>
				<div class="hf-pos-grid">
					<button class="btn btn-default hf-pos-btn" data-cmd="cash">${__("Готівка без решти")} <small>F3</small></button>
					<button class="btn btn-default hf-pos-btn" data-cmd="card">${__("Картка")} <small>F4</small></button>
					<button class="btn btn-default hf-pos-btn" data-cmd="discount">${__("Знижка")} <small>F5</small></button>
					<button class="btn btn-default hf-pos-btn" data-cmd="client">${__("Клієнт / картка")} <small>F6</small></button>
					<button class="btn btn-default hf-pos-btn" data-cmd="postpone">${__("Відкласти")} <small>F7</small></button>
					<button class="btn btn-default hf-pos-btn" data-cmd="resume">${__("Відкладені")}${state.postponed && state.postponed.length ? ` (${state.postponed.length})` : ""} <small>F8</small></button>
					<button class="btn btn-default hf-pos-btn" data-cmd="refund">${__("Повернення")} <small>F9</small></button>
					<button class="btn btn-default hf-pos-btn" data-cmd="cancel">${__("Скасувати чек")}</button>
					<button class="btn btn-default hf-pos-btn" data-cmd="more">${__("Ще…")} <small>F10</small></button>
				</div>
			</div>`);
		main.find("tr[data-idx]").on("click", function () {
			selected = Number(this.dataset.idx);
			main.find("tr[data-idx]").removeClass("sel");
			$(this).addClass("sel");
			focus_scan();
		});
		main.find(".hf-pos-plus").on("click", (e) => change_qty(Number($(e.target).closest("tr").data("idx")), +1));
		main.find(".hf-pos-minus").on("click", (e) => change_qty(Number($(e.target).closest("tr").data("idx")), -1));
		main.find(".hf-pos-del").on("click", (e) => remove(Number($(e.target).closest("tr").data("idx"))));
		main.find(".hf-pos-key").on("click", (e) => key(e.currentTarget.dataset.k));
		main.find("[data-cmd]").on("click", (e) => command(e.currentTarget.dataset.cmd));
		main.find(".hf-pos-scan").on("keydown", (e) => {
			if (e.key === "Enter") {
				e.preventDefault();
				scan(e.target.value);
			}
		});
		const sel = main.find("tr.sel")[0];
		if (sel) sel.scrollIntoView({ block: "nearest" });
		focus_scan();
	}

	function tick() {
		root.find(".hf-pos-clock").text(new Date().toLocaleTimeString("uk-UA", { hour: "2-digit", minute: "2-digit" }));
	}
	setInterval(tick, 15000);

	function focus_scan() {
		if (!dialog_open) setTimeout(() => root.find(".hf-pos-scan").trigger("focus"), 0);
	}

	// the banner outlives the redraw of the screen: «Чек № … пробито, решта …» stays its 3 s after load()
	let banner_timer = null;
	let banner_state = null;
	function banner(text, kind) {
		if (!text) return;
		const ms = kind === "error" ? 8000 : kind === "ok" ? 3000 : 4000;
		banner_state = { text, kind: kind || "error" };
		show_banner();
		clearTimeout(banner_timer);
		banner_timer = setTimeout(() => {
			banner_state = null;
			root.find(".hf-pos-banner").fadeOut();
		}, ms);
	}
	function show_banner() {
		if (banner_state) root.find(".hf-pos-banner").removeClass("error info ok").addClass(banner_state.kind).text(banner_state.text).show();
	}

	// ------------------------------------------------------------ basket

	function scan(text, source = "manual", duration_ms = 0) {
		text = (text || "").trim();
		if (!text || busy) return;
		const star = text.match(/^\*\s*(\d+(?:[.,]\d+)?)$/);
		if (star) {
			next_qty = Number(star[1].replace(",", "."));
			return render();
		}
		logger && logger.emit("scan.input", { code: text, method: source }, "info", duration_ms);
		const qty = next_qty || 1;
		api("scan", { pos_register: state.pos_register, code: text, qty })
			.then((res) => {
				if (res.choose) return choose(res.choose, qty);
				next_qty = null;
				state.receipt = res.receipt;
				selected = null;
				render();
			})
			.catch(() => focus_scan());
	}

	function choose(items, qty) {
		const d = new frappe.ui.Dialog({
			title: __("Виберіть товар"),
			fields: [{ fieldtype: "HTML", fieldname: "list" }],
		});
		d.fields_dict.list.$wrapper.html(
			items
				.map((x) => `<button class="btn btn-default btn-block hf-pos-pick" data-item="${esc(x.item)}" style="text-align:left;margin-bottom:6px">
					<b>${esc(x.item_name)}</b> <span class="text-muted">${esc(x.item_code || "")}</span>
					<span style="float:right">${x.price == null ? `<span class="text-danger">${__("немає ціни")}</span>` : `<b>${money(x.price)} ₴</b>`}
					${x.stock == null ? "" : ` · ${__("залишок")} ${qty_text(x.stock)} ${esc(x.uom || "")}`}</span></button>`)
				.join("")
		);
		d.fields_dict.list.$wrapper.find(".hf-pos-pick").on("click", (e) => {
			d.hide();
			api("add_item", { pos_register: state.pos_register, item: e.currentTarget.dataset.item, qty }).then((res) => {
				next_qty = null;
				state.receipt = res.receipt;
				selected = null;
				render();
			});
		});
		show(d);
	}

	function row_of(idx) {
		return ((state.receipt && state.receipt.rows) || []).find((x) => x.idx === idx);
	}

	function change_qty(idx, delta) {
		const row = row_of(idx);
		if (!row || busy) return;
		set_qty(idx, Math.max(0, Number(row.qty) + delta));
	}

	function set_qty(idx, qty) {
		api("set_qty", { receipt: state.receipt.name, idx, qty }).then((res) => {
			state.receipt = res.receipt;
			render();
		});
	}

	function remove(idx) {
		const row = row_of(idx);
		if (!row) return;
		confirm_box(__("Видалити «{0}» з чека?", [row.item_name]), () =>
			api("remove_row", { receipt: state.receipt.name, idx }).then((res) => {
				state.receipt = res.receipt;
				render();
			})
		);
	}

	function key(k) {
		const input = root.find(".hf-pos-scan");
		const v = input.val() || "";
		if (k === "⌫") input.val(v.slice(0, -1));
		else if (k === "C") {
			input.val("");
			next_qty = null;
			root.find(".hf-pos-qty").text("");
		} else if (k === "×") {
			const n = Number(v.replace(",", "."));
			if (n > 0 && selected && !v.includes("×")) {
				// a number then «×» with a selected row: the quantity of that row
				input.val("");
				return set_qty(selected, n);
			}
			if (n > 0) {
				next_qty = n;
				input.val("");
				root.find(".hf-pos-qty").text("× " + qty_text(n));
			}
		} else input.val(v + k);
		focus_scan();
	}

	// ------------------------------------------------------------ commands

	function has_lines() {
		if (!state.receipt || !(state.receipt.rows || []).length) {
			banner(__("Кошик порожній — скануйте товар"), "info");
			return false;
		}
		return true;
	}

	function command(cmd) {
		if (busy) return;
		if (cmd === "pay") return has_lines() && payment.open("cash");
		if (cmd === "cash") return has_lines() && payment.cash_exact();
		if (cmd === "card") return has_lines() && payment.open("card");
		if (cmd === "postpone") {
			if (!has_lines()) return;
			return api("postpone", { receipt: state.receipt.name }).then(() => {
				banner(__("Чек відкладено"), "ok");
				load();
			});
		}
		if (cmd === "resume") return resume_dialog();
		if (cmd === "cancel") {
			if (!state.receipt) return;
			return confirm_box(__("Скасувати чек?"), () => cancel_receipt());
		}
		if (cmd === "more") return commands.more();
		if (cmd === "discount") return has_lines() && discount_dialog();
		if (cmd === "client") return client_dialog();
		if (cmd === "refund") return commands.refund();
	}

	// «Скасувати чек»: a receipt with rows is cancelled by a cashier only with the PIN of a manager
	function cancel_receipt(manager_pin) {
		return api("cancel_receipt", { receipt: state.receipt.name, manager_pin: manager_pin || null })
			.then(() => {
				banner(__("Чек скасовано"), "info");
				load();
			})
			.catch((r) => {
				if (JSON.stringify(r || {}).includes("PIN керівника")) cancel_pin_dialog();
			});
	}

	function cancel_pin_dialog() {
		const d = new frappe.ui.Dialog({
			title: __("Підтвердження керівника"),
			fields: [{ fieldname: "manager_pin", fieldtype: "Password", label: __("PIN керівника"), reqd: 1 }],
			primary_action_label: __("Скасувати чек"),
			primary_action: (v) => {
				if (!/^\d{4,6}$/.test(v.manager_pin || "")) return frappe.show_alert({ message: __("PIN керівника — від 4 до 6 цифр"), indicator: "red" });
				d.hide();
				cancel_receipt(v.manager_pin);
			},
		});
		beeone_app.pos_pin_input(d);
		d.set_message(__("Скасування чека з товарами: потрібен PIN керівника"));
		show(d);
	}

	// «Знижка»: the selected row or the whole receipt; over the limit of the role — the PIN of a manager
	function discount_dialog(manager) {
		const row = row_of(selected);
		const d = new frappe.ui.Dialog({
			title: manager ? __("Підтвердження керівника") : __("Знижка"),
			fields: [
				{ fieldname: "scope", fieldtype: "Select", label: __("На що"), reqd: 1,
					options: [row ? __("Рядок: {0}", [row.item_name]) : null, __("Весь чек")].filter(Boolean).join("\n"),
					default: row ? __("Рядок: {0}", [row.item_name]) : __("Весь чек") },
				{ fieldname: "percent", fieldtype: "Float", label: __("Знижка, %") },
				{ fieldname: "amount", fieldtype: "Currency", label: __("або сума знижки, ₴") },
				{ fieldtype: "Section Break", hidden: manager ? 0 : 1 },
				{ fieldname: "manager_pin", fieldtype: "Password", label: __("PIN керівника"), hidden: manager ? 0 : 1 },
			],
			primary_action_label: __("Застосувати"),
			primary_action: (v) => {
				if (manager && !/^\d{4,6}$/.test(v.manager_pin || "")) return frappe.show_alert({ message: __("PIN керівника — від 4 до 6 цифр"), indicator: "red" });
				d.hide();
				const args = { receipt: state.receipt.name, idx: v.scope === __("Весь чек") ? null : selected,
					percent: v.percent || null, amount: v.amount || null, manager_pin: manager ? v.manager_pin : null };
				api("set_discount", args)
					.then((res) => {
						state.receipt = res.receipt;
						render();
					})
					.catch((r) => {
						const text = JSON.stringify(r || {});
						if ((!manager && text.includes("перевищує")) || (manager && text.includes("Невірний PIN керівника"))) discount_dialog(true);
					});
			},
			secondary_action_label: __("Прибрати ручні знижки"),
			secondary_action: () => {
				d.hide();
				api("clear_discount", { receipt: state.receipt.name }).then((res) => {
					state.receipt = res.receipt;
					render();
				});
			},
		});
		if (manager) beeone_app.pos_pin_input(d);
		if (manager) d.set_message(__("Знижка понад ліміт вашої ролі: потрібен PIN керівника"));
		show(d);
	}

	// «Клієнт / картка»: a discount card or a customer by the number, the name, the phone or the code
	function client_dialog() {
		const d = new frappe.ui.Dialog({
			title: __("Клієнт або дисконтна картка"),
			fields: [
				{ fieldname: "q", fieldtype: "Data", label: __("Номер картки, назва, телефон або ЄДРПОУ") },
				{ fieldtype: "HTML", fieldname: "list" },
			],
			secondary_action_label: __("Роздрібний покупець"),
			secondary_action: () => {
				d.hide();
				set_client("client", null);
			},
		});
		const list = d.fields_dict.list.$wrapper;
		const search = frappe.utils.debounce(() => {
			const q = d.get_value("q");
			if (!q || q.length < 2) return list.empty();
			frappe.call({ method: API + "find_client", args: { text: q }, silent: true }).then((r) => {
				list.html((r.message || []).map((x) => `<button class="btn btn-default btn-block hf-pos-pick" data-kind="${x.kind}" data-name="${esc(x.name)}" style="text-align:left;margin-bottom:6px">
					${x.kind === "card" ? "💳" : "👤"} <b>${esc(x.title)}</b> <span class="text-muted">${esc(x.detail)}</span></button>`).join("") ||
					`<div class="text-muted">${__("Нічого не знайдено")}</div>`);
				list.find(".hf-pos-pick").on("click", (e) => {
					d.hide();
					set_client(e.currentTarget.dataset.kind, e.currentTarget.dataset.name);
				});
			});
		}, 300);
		d.fields_dict.q.$input.on("input", search);
		show(d);
		setTimeout(() => d.fields_dict.q.$input.trigger("focus"), 200);
	}

	function set_client(kind, name) {
		api("set_client", { pos_register: state.pos_register, kind, name, receipt: state.receipt ? state.receipt.name : null }).then((res) => {
			state.receipt = res.receipt;
			render();
		});
	}

	function resume_dialog() {
		const list = state.postponed || [];
		if (!list.length) return banner(__("Відкладених чеків немає"), "info");
		const d = new frappe.ui.Dialog({ title: __("Відкладені чеки"), fields: [{ fieldtype: "HTML", fieldname: "list" }] });
		d.fields_dict.list.$wrapper.html(
			list
				.map((x) => `<button class="btn btn-default btn-block hf-pos-pick" data-name="${esc(x.name)}" style="text-align:left;margin-bottom:6px">
					${esc(x.time)} — <b>${money(x.amount)} ₴</b> <span class="text-muted">${esc(x.name)}</span></button>`)
				.join("")
		);
		d.fields_dict.list.$wrapper.find(".hf-pos-pick").on("click", (e) => {
			d.hide();
			const go = () => api("resume", { receipt: e.currentTarget.dataset.name }).then(() => load());
			if (state.receipt && (state.receipt.rows || []).length) api("postpone", { receipt: state.receipt.name }).then(go);
			else go();
		});
		show(d);
	}

	function confirm_box(text, yes) {
		dialog_open = true;
		frappe.confirm(
			text,
			() => {
				dialog_open = false;
				yes();
			},
			() => {
				dialog_open = false;
				focus_scan();
			}
		);
	}

	function show(d) {
		dialog_open = true;
		d.onhide = () => {
			dialog_open = false;
			focus_scan();
		};
		// the modal gives the focus back to the button that opened it when it is hidden: the scan field takes it again
		d.$wrapper.one("hidden.bs.modal", () => focus_scan());
		d.show();
	}

    const scans = [];
    let burst = "", burst_start = 0, last_key = 0, scan_timer = null, dialog_input = null;
    function finish_burst() {
        clearTimeout(scan_timer);
        if (burst.length > 1 && last_key - burst_start < 50 * (burst.length - 1)) {
            scans.push({ code: burst, duration: last_key - burst_start });
            root.find(".hf-pos-scan").val("");
        }
        burst = "";
        drain_scans();
    }
    function drain_scans() {
        if (frappe.get_route_str() !== "pos-workplace" || dialog_open || $(".modal.show").length || busy || !scans.length) return;
        const entry = scans.shift();
        scan(entry.code, entry.method || "keyboard_scanner", entry.duration);
    }
    setInterval(drain_scans, 100);
    document.addEventListener("keydown", (e) => {
        if (frappe.get_route_str() !== "pos-workplace" || !state.shift || e.ctrlKey || e.metaKey || e.altKey) return;
        const now = performance.now();
        if (e.key === "Enter" && burst.length > 1 && now - last_key < 100) {
            e.preventDefault(); e.stopImmediatePropagation(); finish_burst(); return;
        }
        if (e.key.length !== 1) return;
        if (!burst || now - last_key >= 50) {
            burst = ""; burst_start = now;
            dialog_input = dialog_open && e.target && typeof e.target.value === "string"
                ? { element: e.target, value: e.target.value } : null;
        }
        burst += e.key;
        last_key = now;
        clearTimeout(scan_timer);
        scan_timer = setTimeout(finish_burst, 100);
        if (burst.length > 1) {
            e.preventDefault(); e.stopImmediatePropagation();
            // Remove the first scanner character from a dialog input after classifying the burst.
            if (dialog_input && burst.length === 2) dialog_input.element.value = dialog_input.value;
        }
    }, true);

	// ------------------------------------------------------------ keys and scanner

	$(document).on("keydown.hfpos", (e) => {
		if (frappe.get_route_str() !== "pos-workplace" || !state.shift) return;
		if (dialog_open || $(".modal.show").length) {
			// Esc closes the dialog even when the focus is already back in the scan field (a message of the screen)
			if (e.key === "Escape") {
				if (!$(e.target).closest(".modal").length) $(".modal.show").last().modal("hide");
				focus_scan();
			}
			return;
		}
		const map = { F2: "pay", F3: "cash", F4: "card", F5: "discount", F6: "client", F7: "postpone", F8: "resume", F9: "refund", F10: "more" };
		if (map[e.key]) {
			e.preventDefault();
			return command(map[e.key]);
		}
		const input = root.find(".hf-pos-scan");
		const in_scan = document.activeElement === input[0];
		const rows = (state.receipt && state.receipt.rows) || [];
		if ((e.key === "+" || e.key === "-") && !(in_scan && input.val())) {
			e.preventDefault();
			if (selected) change_qty(selected, e.key === "+" ? 1 : -1);
		} else if (e.key === "Delete" && !(in_scan && input.val())) {
			e.preventDefault();
			if (selected) remove(selected);
		} else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
			e.preventDefault();
			const i = rows.findIndex((x) => x.idx === selected);
			const next = rows[Math.min(rows.length - 1, Math.max(0, i + (e.key === "ArrowUp" ? -1 : 1)))];
			if (next) {
				selected = next.idx;
				render();
			}
		} else if (e.key === "Escape") {
			input.val("");
			focus_scan();
		} else if (!in_scan && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
			// a scanner works as a keyboard: whatever has the focus, the code goes to the scan field
			input.trigger("focus");
		}
	});

	const wanted = (frappe.route_options || {}).pos_register;
	frappe.route_options = null;
	load(wanted);
};
