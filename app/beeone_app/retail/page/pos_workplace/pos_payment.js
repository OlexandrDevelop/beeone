// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// The payment of the cashier workplace (docs/роздріб/робоче-місце-касира.md «Оплата (діалог)», ROZ-304):
// received cash, quick sums, change, card (≤ the rest, the authorization code and the RRN of the terminal), cash + card
// in one receipt. A cloud provider fiscalizes on the server; «Апаратний РРО MG» gets the task for the cash program
// (beeone_app.pos_agent, pos_agent.js, for the program of ROZ-308) and its result goes back to confirm_fiscal. Events of the group «Оплата».
(() => {
	frappe.provide("beeone_app");
	const MG = "mg_helpmicro";
	const round2 = (v) => Math.round((Number(v) || 0) * 100) / 100;

	beeone_app.POSPayment = class {
		// ctx: { api, state(), logger(), money, esc, show, banner, load }
		constructor(ctx) {
			this.ctx = ctx;
		}

		emit(event, data, level) {
			const logger = this.ctx.logger();
			if (logger) logger.emit(event, data, level);
		}

		open(kind) {
			const { money, esc } = this.ctx;
			const receipt = this.ctx.state().receipt;
			const total = round2(receipt.total);
			const quick = [total, 50, 100, 200, 500, 1000].filter((v, i) => i === 0 || v > total);
			const d = new frappe.ui.Dialog({ title: __("Оплата"), size: "extra-large", fields: [{ fieldtype: "HTML", fieldname: "body" }] });
			d.$wrapper.addClass("hf-pos-paydialog");
			d.fields_dict.body.$wrapper.html(`<div class="hf-pos-paybox">
				<div class="hf-pos-paytotal">${__("До сплати")}: <b>${money(total)}</b> ₴</div>
				${receipt.status === "fiscal_error" ? `<div class="hf-pos-err">${esc(receipt.provider_message || __("Помилка фіскалізації"))}</div>` : ""}
				<div class="btn-group hf-pos-kinds"><button class="btn btn-default" data-kind="cash">${__("Готівка")}</button>
					<button class="btn btn-default" data-kind="card">${__("Картка")}</button>
					<button class="btn btn-default" data-kind="mixed">${__("Готівка + картка")}</button></div>
				<div class="hf-pos-cashpart">
					<div class="hf-pos-mixed"><label>${__("Готівкою")}</label>
						<input type="number" step="0.01" min="0" class="form-control input-lg hf-pos-cash" value="0.00"></div>
					<label>${__("Отримано")}</label>
					<input type="number" step="0.01" min="0" class="form-control input-lg hf-pos-received" value="${total.toFixed(2)}">
					<div class="hf-pos-quick">${quick
						.map((v, i) => `<button class="btn btn-default" data-v="${v}">${i === 0 ? __("Без решти") : v}</button>`)
						.join("")}</div>
					<div class="hf-pos-change">${__("Решта")}: <b>0,00</b> ₴</div></div>
				<div class="hf-pos-cardpart"><div class="hf-pos-cardsum">${__("Карткою")}: <b>0,00</b> ₴</div>
					<label>${__("Код авторизації")}</label><input type="text" maxlength="20" class="form-control input-lg hf-pos-auth">
					<label>RRN</label><input type="text" maxlength="20" class="form-control input-lg hf-pos-rrn"></div>
				<button class="btn btn-primary hf-pos-btn hf-pos-pay hf-pos-go">${__("Пробити")} <small>Enter</small></button></div>`);
			const box = d.fields_dict.body.$wrapper;
			const received = box.find(".hf-pos-received");
			const cash_input = box.find(".hf-pos-cash");
			let mode = kind;
			let paid = false;
			// the cash part of the receipt and the card part (the rest, never over it)
			const parts = () => {
				const cash = mode === "cash" ? total : mode === "card" ? 0 : Math.min(round2(cash_input.val()), total);
				return { cash, card: round2(total - cash) };
			};
			const update = () => {
				box.find("[data-kind]").removeClass("btn-primary").filter(`[data-kind=${mode}]`).addClass("btn-primary");
				const { cash, card } = parts();
				box.find(".hf-pos-cashpart").toggle(mode !== "card");
				box.find(".hf-pos-mixed").toggle(mode === "mixed");
				box.find(".hf-pos-cardpart").toggle(mode !== "cash");
				box.find(".hf-pos-cardsum b").text(money(card));
				box.find(".hf-pos-change b").text(money(Math.max(0, round2(received.val()) - cash)));
			};
			box.find("[data-kind]").on("click", (e) => {
				mode = e.currentTarget.dataset.kind;
				if (mode === "mixed") received.val(round2(cash_input.val()).toFixed(2));
				this.emit("pay.method", { kind: mode });
				update();
			});
			box.find("[data-v]").on("click", (e) => {
				const v = Number(e.currentTarget.dataset.v);
				received.val((v === total ? parts().cash : v).toFixed(2));
				update();
			});
			received.on("input", update);
			cash_input.on("input", () => {
				received.val(round2(cash_input.val()).toFixed(2));
				update();
			});
			const go = () => {
				const { cash, card } = parts();
				const got = mode === "card" ? 0 : round2(received.val());
				const auth_code = (box.find(".hf-pos-auth").val() || "").trim();
				const rrn = (box.find(".hf-pos-rrn").val() || "").trim();
				const refuse = (message) => frappe.show_alert({ message, indicator: "red" });
				if (mode === "mixed" && (cash <= 0 || card <= 0)) return refuse(__("Вкажіть суму готівкою, меншу за суму чека"));
				if (cash && got < cash - 0.001) return refuse(__("Отримано менше, ніж до сплати"));
				if (card && (!auth_code || !rrn)) return refuse(__("Вкажіть код авторизації й RRN з чека термінала"));
				paid = true;
				d.hide();
				this.emit("pay.amount", { cash, card, received: got, change: cash ? round2(Math.max(0, got - cash)) : 0 });
				if (card) this.emit("pay.terminal", { amount: card, auth_code, rrn });
				this.pay({ cash, card, received: got, auth_code, rrn });
			};
			box.find(".hf-pos-go").on("click", go);
			box.on("keydown", (e) => {
				if (e.key === "Enter") {
					e.preventDefault();
					go();
				}
			});
			this.emit("pay.open", { total, kind });
			this.ctx.show(d);
			const hide = d.onhide;
			d.onhide = () => {
				if (!paid) this.emit("pay.back", { total });
				if (hide) hide();
			};
			update();
			setTimeout(() => (mode === "card" ? box.find(".hf-pos-auth") : received).trigger("focus").trigger("select"), 200);
		}

		// F3 «Готівка без решти»
		cash_exact() {
			const total = round2(this.ctx.state().receipt.total);
			this.emit("pay.amount", { cash: total, card: 0, received: total, change: 0 });
			return this.pay({ cash: total, card: 0, received: total });
		}

		async pay(p) {
			const { api, state, banner, load } = this.ctx;
			const receipt = state().receipt.name;
			const args = { receipt, cash: p.cash, card: p.card, cash_received: p.received, auth_code: p.auth_code, rrn: p.rrn };
			try {
				const agent = state().fiscal_provider === MG ? this.agent() : null;
				if (agent) {
					// the tables Tax / Pay of the device; the server maps the receipt to them in the task
					const tables = await agent.tables();
					args.tax = JSON.stringify(tables.Tax || []);
					args.pay_table = JSON.stringify(tables.Pay || []);
				}
				let res = await api("pay", args);
				if (res.task && agent) {
					// on a retry the program checks the last receipt of the device first (the same task, no duplicate)
					const response = await agent.run(res.task);
					if (response && response.duplicate_check) this.emit("fiscal.duplicate_check", response.duplicate_check);
					res = await api("confirm_fiscal", { receipt, result: JSON.stringify(response) });
				}
				this.done(res);
			} catch (e) {
				if (e && e.agent) {
					// the program answered (the device is not found, an error of the device): its text; nothing answered — the same task
					// again after «Оплата», the program checks the last receipt of the device first
					banner(e.answered ? `${e.message} — ${__("натисніть «Оплата», щоб повторити")}`
						: __("Програма каси не відповідає: перевірте, що її запущено, і натисніть «Оплата», щоб повторити"), "error");
					this.emit("fiscal.error", { message: String(e.message || e), code: e.code, shown: "agent" }, "error");
				}
			}
			load();
		}

		agent() {
			const agent = beeone_app.pos_agent;
			if (!agent || !agent.tables || !agent.run) {
				const error = new Error("beeone_app.pos_agent is not available");
				error.agent = true;
				throw error;
			}
			const wrap = (fn) => (...a) => Promise.resolve(fn.apply(agent, a)).catch((e) => {
				const error = new Error(String((e && e.message) || e));
				error.agent = true;
				error.answered = !!(e && e.answered);
				error.code = e && e.code;
				throw error;
			});
			return { tables: wrap(agent.tables), run: wrap(agent.run) };
		}

		done(res) {
			const { banner, money } = this.ctx;
			if (res.status === "fiscalized" || res.status === "offline_pending") {
				const change = res.change ? `, ${__("решта")} ${money(res.change)} ₴` : "";
				const what = res.status === "offline_pending" ? __("Чек збережено офлайн") : __("Чек № {0} пробито", [res.fiscal_code || ""]);
				banner(what + change, "ok");
			} else if (res.status === "fiscal_error") {
				banner(`${res.message || __("Помилка фіскалізації")} — ${__("натисніть «Оплата», щоб повторити")}`, "error");
			} else {
				banner(__("Чек передано апарату, очікується результат"), "info");
			}
		}
	};
})();
