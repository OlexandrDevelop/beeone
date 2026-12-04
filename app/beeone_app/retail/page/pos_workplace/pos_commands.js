// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// The commands of the cashier workplace besides the basket and the payment (docs/роздріб/робоче-місце-касира.md
// «Команди (кнопки)», ROZ-305): open the shift, X-report, close the shift with the counted cash (Z), service cash-in /
// cash-out, return by the receipt, copy of the receipt, open the drawer, send the diagnostics, exit. The server writes
// the events of the journal (shift.*, refund.*, receipt.copy, agent.drawer, agent.diagnostics, kiosk.logout); here only
// the reactions of the page (refund.pick, agent.* answers of the cash program).
(() => {
	frappe.provide("beeone_app");

	// the PIN of a manager (4–6 digits, docs «Рішення: PIN керівника»): a numeric field the browser does not remember
	const pin_input = (d) => d.fields_dict.manager_pin.$input.attr({ inputmode: "numeric", maxlength: 6, autocomplete: "off" });
	beeone_app.pos_pin_input = pin_input;

	beeone_app.POSCommands = class {
		// ctx: { api, state(), logger(), money, esc, qty_text, show, banner, load, page_state() }
		constructor(ctx) {
			this.ctx = ctx;
		}

		// a refused call is already shown in the banner and in the journal (api of the page): nothing to do here
		quiet(promise) {
			return promise.catch(() => null);
		}

		emit(event, data, level) {
			const logger = this.ctx.logger();
			if (logger) logger.emit(event, data, level);
		}

		agent(name) {
			const agent = beeone_app.pos_agent;
			return agent && typeof agent[name] === "function" ? agent : null;
		}

		// «Ще…»: the commands of the table «Команди» that have no own button
		more() {
			const { state, show } = this.ctx;
			const d = new frappe.ui.Dialog({ title: __("Ще…"), fields: [{ fieldtype: "HTML", fieldname: "list" }] });
			const items = [
				["in", __("Службове внесення")],
				["out", __("Службова видача")],
				["x", __("X-звіт")],
				["copy", __("Копія чека")],
				["drawer", __("Відкрити скриньку")],
			];
			if (state().can_close_shift) items.push(["close", __("Закрити зміну")]);
			items.push(["diag", __("Надіслати діагностику")]);
			d.fields_dict.list.$wrapper.html(
				items.map(([k, t]) => `<button class="btn btn-default btn-block hf-pos-btn" data-k="${k}">${t}</button>`).join("")
			);
			d.fields_dict.list.$wrapper.find("[data-k]").on("click", (e) => {
				d.hide();
				const run = {
					in: () => this.cash("service_in"),
					out: () => this.cash("service_out"),
					x: () => this.x_report(),
					copy: () => this.receipt_copy(),
					drawer: () => this.open_drawer(),
					close: () => this.close_shift(),
					diag: () => this.diagnostics(),
				};
				run[e.currentTarget.dataset.k]();
			});
			show(d);
		}

		// «Апаратний РРО MG»: the task of the server goes to the cash program, its envelope back to `method` of the server,
		// which writes the shift / the report only then (also a refusal of the device: the server keeps and shows its text)
		async device(res, method, args) {
			if (!res || !res.task) return res;
			const { api, banner } = this.ctx;
			const agent = this.agent("run");
			if (!agent) {
				banner(__("Програма каси не відповідає: перевірте, що її запущено"), "error");
				return null;
			}
			let response;
			try {
				response = await agent.run(res.task);
			} catch (e) {
				this.emit("fiscal.error", { operation: res.task.operation, message: String((e && e.message) || e), code: e && e.code, shown: "agent" }, "error");
				banner(e && e.answered ? e.message : __("Програма каси не відповідає: перевірте, що її запущено"), "error");
				return null;
			}
			return this.quiet(api(method, { ...args, result: JSON.stringify(response) }));
		}

		async open_shift() {
			const { api, state, banner, load } = this.ctx;
			const args = { pos_register: state().pos_register };
			const res = await this.device(await this.quiet(api("open_shift", args)), "confirm_open_shift", args);
			if (!res) return;
			banner(__("Зміну відкрито"), "ok");
			load();
		}

		async x_report() {
			const { api, state, money } = this.ctx;
			const args = { shift: state().shift };
			const x = await this.device(await this.quiet(api("x_report", args)), "confirm_x_report", args);
			if (!x) return;
			const rows = [
				[__("Продаж готівкою"), x.sell_cash],
				[__("Продаж карткою"), x.sell_card],
				[__("Повернення готівкою"), x.return_cash],
				[__("Повернення карткою"), x.return_card],
				[__("Внесення"), x.service_in],
				[__("Видача"), x.service_out],
				[__("Готівки в касі"), x.expected_cash],
			];
			frappe.msgprint({
				title: __("X-звіт"),
				message: `<table class="table table-bordered hf-pos-xreport">${rows.map(([t, v]) => `<tr><td>${t}</td><td class="text-right">${money(v)}</td></tr>`).join("")}
					<tr><td>${__("Чеків продажу / повернення")}</td><td class="text-right">${x.receipts_count || 0} / ${x.returns_count || 0}</td></tr></table>`,
			});
		}

		close_shift() {
			const { api, state, money, show, banner, load } = this.ctx;
			this.quiet(api("expected_cash", { shift: state().shift }).then((r) => {
				const d = new frappe.ui.Dialog({
					title: __("Закрити зміну"),
					fields: [
						{ fieldtype: "HTML", options: `<p>${__("Має бути готівки в касі")}: <b>${money(r.expected_cash)} ₴</b></p>` },
						{ fieldname: "counted", fieldtype: "Currency", label: __("Фактично готівки в касі"), default: r.expected_cash, reqd: 1 },
					],
					primary_action_label: __("Закрити зміну (Z-звіт)"),
					primary_action: async (v) => {
						d.hide();
						const args = { shift: state().shift };
						const res = await this.device(await this.quiet(api("close_shift", { ...args, counted_cash: v.counted })), "confirm_close_shift", args);
						if (res) {
							const diff = Number(res.cash_difference) || 0;
							banner(
								__("Зміну закрито, Z-звіт № {0}", [res.z_report_no || ""]) +
									(diff ? ` · ${__("розбіжність готівки")} ${money(diff)} ₴` : ""),
								diff ? "info" : "ok"
							);
						}
						// also after a refusal: the shift is «Закривається» / «Помилка закриття» («Повторити закриття»)
						load();
					},
				});
				show(d);
			}));
		}

		// «Внесення» / «Видача»
		cash(kind) {
			const { api, state, money, show, banner, load } = this.ctx;
			const d = new frappe.ui.Dialog({
				title: kind === "service_in" ? __("Службове внесення") : __("Службова видача"),
				fields: [
					{ fieldname: "amount", fieldtype: "Currency", label: __("Сума"), reqd: 1 },
					{ fieldname: "purpose", fieldtype: "Data", label: __("Призначення") },
				],
				primary_action_label: kind === "service_in" ? __("Внести") : __("Видати"),
				primary_action: async (v) => {
					d.hide();
					// «Апаратний РРО MG»: the document is written by `confirm_cash_movement` after the device printed it
					const args = { pos_register: state().pos_register };
					const res = await this.device(await this.quiet(api("cash_movement", { ...args, kind, amount: v.amount, purpose: v.purpose })),
						"confirm_cash_movement", args);
					if (!res) return;
					banner((kind === "service_in" ? __("Внесено") : __("Видано")) + ` ${money(v.amount)} ₴ · ${res.fiscal_code || res.name}`, "ok");
					load();
				},
			});
			show(d);
		}

		// «Повернення»: the receipt of the sale, the rows and quantities, the reason, the money in cash or to the card
		refund() {
			const { api, state, show } = this.ctx;
			const d = new frappe.ui.Dialog({
				title: __("Повернення по чеку"),
				fields: [{ fieldname: "q", fieldtype: "Data", label: __("Фіскальний номер або номер чека"), reqd: 1 }],
				primary_action_label: __("Знайти чек"),
				primary_action: (v) => {
					this.quiet(api("find_sale", { text: v.q, pos_register: state().pos_register }).then((sale) => {
						d.hide();
						this.refund_rows(sale);
					}));
				},
			});
			show(d);
		}

		refund_rows(sale) {
			const { esc, money, qty_text, show } = this.ctx;
			const fields = [{ fieldtype: "HTML", options: `<p>${__("Чек")} <b>${esc(sale.fiscal_code || sale.receipt)}</b> ${__("від")} ${esc(sale.date)}, ${money(sale.total)} ₴</p>` }];
			sale.rows.forEach((x) => fields.push({ fieldname: "q" + x.idx, fieldtype: "Float", label: `${x.item_name} (${__("можна")} ${qty_text(x.qty)}, ${money(x.price)} ₴)`, default: 0 }));
			fields.push(
				{ fieldname: "reason", fieldtype: "Data", label: __("Причина повернення"), reqd: 1 },
				{ fieldname: "kind", fieldtype: "Select", label: __("Повернути гроші"), options: [__("Готівкою"), __("На картку")].join("\n"),
					default: sale.payment_kind === "card" ? __("На картку") : __("Готівкою") }
			);
			const d = new frappe.ui.Dialog({
				title: __("Що повертаємо"),
				fields,
				primary_action_label: __("Повернути"),
				primary_action: (v) => {
					const rows = sale.rows.map((x) => ({ idx: x.idx, qty: v["q" + x.idx] || 0 })).filter((x) => x.qty > 0);
					if (!rows.length) return frappe.show_alert({ message: __("Вкажіть кількість хоча б одного товару"), indicator: "red" });
					d.hide();
					this.emit("refund.pick", { receipt: sale.receipt, rows });
					this.make_return({ receipt: sale.receipt, rows, reason: v.reason, payment_kind: v.kind === __("На картку") ? "card" : "cash" });
				},
			});
			show(d);
		}

		async make_return(args, manager) {
			const { api, state, money, banner, load } = this.ctx;
			const register = { pos_register: state().pos_register };
			const call = { ...register, ...args, ...(manager || {}) };
			if (state().fiscal_provider === "mg_helpmicro") {
				// the tables Tax / Pay of the device: the server maps the rows of the return to them in the task
				const agent = this.agent("tables");
				if (!agent) return banner(__("Програма каси не відповідає: перевірте, що її запущено"), "error");
				try {
					const tables = await agent.tables();
					call.tax = JSON.stringify(tables.Tax || []);
					call.pay_table = JSON.stringify(tables.Pay || []);
				} catch (e) {
					this.emit("fiscal.error", { operation: "refund", message: String((e && e.message) || e), code: e && e.code, shown: "agent" }, "error");
					return banner(e && e.answered ? e.message : __("Програма каси не відповідає: перевірте, що її запущено"), "error");
				}
			}
			let res;
			try {
				res = await api("make_return", call);
			} catch (r) {
				// without the right «Повернення» the PIN of a manager allows it once; a wrong PIN is asked again
				const text = JSON.stringify(r || {});
				if (!manager && text.includes("Немає права оформлювати повернення")) this.manager(args);
				else if (manager && text.includes("Невірний PIN керівника")) this.manager(args);
				return;
			}
			// «Апаратний РРО MG»: the return is written by `confirm_return` after the device printed the refund
			res = await this.device(res, "confirm_return", register);
			if (!res) return;
			banner(__("Повернення {0} пробито: {1} ₴", [res.fiscal_code || res.name, money(res.amount)]), "ok");
			load();
		}

		manager(args) {
			const d = new frappe.ui.Dialog({
				title: __("Підтвердження керівника"),
				fields: [{ fieldname: "manager_pin", fieldtype: "Password", label: __("PIN керівника"), reqd: 1 }],
				primary_action_label: __("Повернути"),
				primary_action: (v) => {
					if (!/^\d{4,6}$/.test(v.manager_pin || "")) return frappe.show_alert({ message: __("PIN керівника — від 4 до 6 цифр"), indicator: "red" });
					d.hide();
					this.make_return(args, { manager_pin: v.manager_pin });
				},
			});
			pin_input(d);
			d.set_message(__("Повернення без права касира: потрібен PIN керівника"));
			this.ctx.show(d);
		}

		// «Копія чека»: on «Апаратний РРО MG» the device prints it (the cash program), otherwise a repeated print
		async receipt_copy() {
			const { api, state, banner } = this.ctx;
			const res = await this.quiet(api("receipt_copy", { pos_register: state().pos_register }));
			if (!res) return;
			if (res.task) {
				const agent = this.agent("run");
				if (!agent) return banner(__("Програма каси не відповідає: перевірте, що її запущено"), "error");
				try {
					const done = await agent.run(res.task);
					if (done && done.ok === false) {
						// the device refused the copy (paper, the state of the shift): its text, nothing is printed
						this.emit("fiscal.error", { operation: "copy", receipt: res.receipt, codes: done.codes, message: done.message, shown: "device" }, "error");
						return banner(done.message || __("Помилка фіскалізації"), "error");
					}
					banner(__("Копію чека {0} надруковано", [res.fiscal_code || res.receipt]), "ok");
				} catch (e) {
					this.emit("fiscal.error", { operation: "copy", message: String((e && e.message) || e), shown: "agent" }, "error");
					banner(e && e.answered ? e.message : __("Програма каси не відповідає: перевірте, що її запущено"), "error");
				}
				return;
			}
			window.open(res.print_url, "_blank");
			banner(__("Копія чека {0}", [res.fiscal_code || res.receipt]), "ok");
		}

		// «Відкрити скриньку»: `drawer/open` of the cash program of the register
		async open_drawer() {
			const { api, state, banner } = this.ctx;
			if (!(await this.quiet(api("open_drawer", { pos_register: state().pos_register })))) return;
			const agent = this.agent("drawer");
			if (!agent) {
				this.emit("agent.drawer", { result: "no_agent" }, "warning");
				return banner(__("Програма каси не відповідає: перевірте, що її запущено"), "error");
			}
			try {
				await agent.drawer();
				this.emit("agent.drawer", { result: "opened" });
				banner(__("Скриньку відкрито"), "ok");
			} catch (e) {
				this.emit("agent.drawer", { result: "error", message: String((e && e.message) || e) }, "error");
				banner(e && e.answered ? `${__("Скриньку не відкрито")}: ${e.message}` : __("Скриньку не відкрито: перевірте програму каси"), "error");
			}
		}

		// «Надіслати діагностику»: the state of the page goes to the journal, the cashier sees the number of the session
		async diagnostics() {
			const { api, state, page_state } = this.ctx;
			const agent = this.agent("diagnostics");
			if (agent) {
				// the package of the cash program goes to the journal by the program itself
				Promise.resolve(agent.diagnostics()).catch((e) => this.emit("agent.diagnostics", { error: String((e && e.message) || e) }, "warning"));
			}
			const logger = this.ctx.logger();
			if (logger) logger.flush();
			const res = await this.quiet(api("send_diagnostics", { pos_register: state().pos_register, page_state: JSON.stringify(page_state()) }));
			if (!res) return;
			frappe.msgprint({ title: __("Надіслати діагностику"), message: `<div class="hf-pos-diag">${frappe.utils.escape_html(res.message)}</div>`, indicator: "green" });
		}

		// «Вийти»: not while the payment dialog is open; in the cashier mode it is the only exit. Confirmed first, then the
		// event `kiosk.logout`, then the end of the login session (the event never keeps the cashier in)
		logout() {
			const { api, state, banner } = this.ctx;
			if ($(".hf-pos-paydialog.show, .hf-pos-paydialog:visible").length) return banner(__("Спершу завершіть або закрийте оплату"), "info");
			frappe.confirm(__("Вийти з робочого місця касира?"), async () => {
				await this.quiet(api("logout", { pos_register: state().pos_register }));
				const logger = this.ctx.logger();
				if (logger) logger.close();
				frappe.call({ method: "logout", callback: (r) => !r.exc && frappe.app.redirect_to_login() });
			});
		}
	};
})();
