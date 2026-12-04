// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Групове перепроведення документів» (docs/адміністрування/групове-перепроведення.md):
// parameters, document kinds with search and «select all», counting, the run with a live progress bar
// (processed / posted / errors / current document / time), the result with the error table.
frappe.provide("beeone_app.batch_reposting");

frappe.pages["batch_reposting"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Групове перепроведення документів"),
		single_column: true,
	});
	beeone_app.batch_reposting.page = new beeone_app.batch_reposting.Page(page);
};

beeone_app.batch_reposting.API = "beeone_app.administration.page.batch_reposting.batch_reposting.";
const BR_SETTINGS = "beeone-batch-reposting";

beeone_app.batch_reposting.Page = class {
	constructor(page) {
		this.page = page;
		this.types = [];
		this.selected = new Set();
		this.running = false;
		this.make();
		this.load_types();
	}

	esc(v) {
		return frappe.utils.escape_html(v == null ? "" : String(v));
	}

	saved() {
		try {
			return JSON.parse(localStorage.getItem(BR_SETTINGS) || "{}");
		} catch (e) {
			return {};
		}
	}

	save() {
		const v = this.values();
		localStorage.setItem(BR_SETTINGS, JSON.stringify({ ...v, document_types: [...this.selected] }));
	}

	make() {
		const $body = $(this.page.body).addClass("hf-br");
		$body.html(`
			<div class="hf-br-intro">
				<div class="hf-br-icon">${frappe.utils.icon("refresh", "md")}</div>
				<div>
					<div class="hf-br-title">${__("Повторне проведення документів за період")}</div>
					<div class="hf-br-sub">${__("Перезаписує рухи документів по регістрах у порядку дати й часу. Дані документів не змінюються.")}</div>
				</div>
			</div>
			<div class="hf-br-grid">
				<section class="hf-br-card hf-br-params">
					<div class="hf-br-card-title">${__("Параметри")}</div>
					<div class="hf-br-fields"></div>
				</section>
				<section class="hf-br-card hf-br-types">
					<div class="hf-br-card-title">${__("Види документів")}
						<span class="hf-br-badge hf-br-types-count">0</span>
						<span class="hf-br-links">
							<a data-act="all">${__("Вибрати всі")}</a> · <a data-act="none">${__("Зняти всі")}</a>
						</span>
					</div>
					<input type="search" class="form-control hf-br-search" placeholder="${__("Пошук виду документа")}">
					<div class="hf-br-type-list"><div class="hf-br-muted">${__("Завантаження…")}</div></div>
				</section>
			</div>
			<section class="hf-br-card hf-br-run">
				<div class="hf-br-actions">
					<div class="hf-br-count-text hf-br-muted">${__("Кількість документів: —")}</div>
					<button class="btn btn-default btn-sm hf-br-count">${__("Порахувати")}</button>
					<button class="btn btn-primary btn-sm hf-br-start">${frappe.utils.icon("refresh", "sm")} ${__("Перепровести")}</button>
				</div>
				<div class="hf-br-progress" hidden>
					<div class="hf-br-bar"><div class="hf-br-bar-fill"></div></div>
					<div class="hf-br-stats">
						<div class="hf-br-stat"><span>${__("Оброблено")}</span><b class="hf-br-processed">0</b></div>
						<div class="hf-br-stat is-ok"><span>${__("Проведено")}</span><b class="hf-br-posted">0</b></div>
						<div class="hf-br-stat is-err"><span>${__("Помилок")}</span><b class="hf-br-failed">0</b></div>
						<div class="hf-br-stat"><span>${__("Час")}</span><b class="hf-br-time">0:00</b></div>
						<div class="hf-br-stat hf-br-pct-wrap"><span>${__("Виконано")}</span><b class="hf-br-pct">0%</b></div>
					</div>
					<div class="hf-br-current hf-br-muted"></div>
				</div>
				<div class="hf-br-result" hidden></div>
			</section>
		`);
		this.$body = $body;

		const saved = this.saved();
		const first_of_month = frappe.datetime.month_start();
		const fields = [
			{ fieldname: "period_from", label: __("Період з"), fieldtype: "Date", reqd: 1, default: saved.period_from || first_of_month },
			{ fieldname: "period_to", label: __("Період по"), fieldtype: "Date", reqd: 1, default: saved.period_to || frappe.datetime.get_today() },
			{ fieldname: "organization", label: __("Організація"), fieldtype: "Link", options: "Organization", default: saved.organization || "" },
			{
				fieldname: "scope",
				label: __("Що перепроводити"),
				fieldtype: "Select",
				options: [
					{ value: "posted", label: __("Проведені") },
					{ value: "all", label: __("Проведені і непроведені") },
				],
				default: saved.scope || "posted",
			},
			{
				fieldname: "on_error",
				label: __("При помилці"),
				fieldtype: "Select",
				options: [
					{ value: "continue", label: __("Пропустити і продовжити") },
					{ value: "stop", label: __("Зупинитися") },
				],
				default: saved.on_error || "continue",
			},
			{ fieldname: "restore_sequences", label: __("Відновити послідовності"), fieldtype: "Check", default: saved.restore_sequences ?? 1 },
			{ fieldname: "background", label: __("У фоні (для великої кількості документів)"), fieldtype: "Check", default: saved.background ?? 0 },
		];
		this.controls = {};
		const $fields = $body.find(".hf-br-fields");
		fields.forEach((df) => {
			const $w = $(`<div class="hf-br-field" data-fieldname="${df.fieldname}"></div>`).appendTo($fields);
			const control = frappe.ui.form.make_control({
				df: { ...df, change: () => this.on_change(df.fieldname) },
				parent: $w,
				render_input: true,
			});
			control.set_value(df.default);
			this.controls[df.fieldname] = control;
		});
		this.$scope_warn = $(`<div class="hf-br-warn" hidden>${__("Будуть проведені також документи, збережені без проведення")}</div>`).appendTo($fields);

		$body.on("click", ".hf-br-links a", (e) => {
			const act = $(e.currentTarget).attr("data-act");
			const visible = this.visible_types();
			visible.forEach((t) => (act === "all" ? this.selected.add(t.name) : this.selected.delete(t.name)));
			this.render_types();
			this.reset_count();
		});
		$body.on("input", ".hf-br-search", () => this.render_types());
		$body.on("change", ".hf-br-type input", (e) => {
			const name = $(e.currentTarget).attr("data-name");
			e.currentTarget.checked ? this.selected.add(name) : this.selected.delete(name);
			this.update_types_count();
			this.reset_count();
		});
		$body.find(".hf-br-count").on("click", () => this.count());
		$body.find(".hf-br-start").on("click", () => this.start());
	}

	on_change(fieldname) {
		if (this.running) return;
		const v = this.values();
		if (fieldname === "period_from" && v.period_from && v.period_to && v.period_from > v.period_to) {
			this.controls.period_to.set_value(v.period_from);
		}
		if (fieldname === "period_to" && v.period_from && v.period_to && v.period_to < v.period_from) {
			this.controls.period_from.set_value(v.period_to);
		}
		this.$scope_warn.prop("hidden", v.scope !== "all");
		// only the parameters that select the documents clear the count
		if (["period_from", "period_to", "organization", "scope"].includes(fieldname)) this.reset_count();
	}

	values() {
		const out = {};
		Object.entries(this.controls || {}).forEach(([k, c]) => (out[k] = c.get_value()));
		return out;
	}

	load_types() {
		frappe.call(beeone_app.batch_reposting.API + "get_postable_doctypes").then((r) => {
			this.types = (r.message || []).map((name) => ({ name, label: __(name) }));
			this.types.sort((a, b) => a.label.localeCompare(b.label, "uk"));
			const saved = this.saved().document_types;
			const known = new Set(this.types.map((t) => t.name));
			(saved && saved.length ? saved.filter((n) => known.has(n)) : [...known]).forEach((n) => this.selected.add(n));
			this.render_types();
		});
	}

	visible_types() {
		const q = (this.$body.find(".hf-br-search").val() || "").trim().toLowerCase();
		return this.types.filter((t) => !q || t.label.toLowerCase().includes(q) || t.name.toLowerCase().includes(q));
	}

	render_types() {
		const list = this.visible_types();
		const html = list.length
			? list
					.map(
						(t) =>
							`<label class="hf-br-type${this.selected.has(t.name) ? " is-on" : ""}">` +
							`<input type="checkbox" data-name="${this.esc(t.name)}"${this.selected.has(t.name) ? " checked" : ""}${this.running ? " disabled" : ""}>` +
							`<span>${this.esc(t.label)}</span></label>`
					)
					.join("")
			: `<div class="hf-br-muted">${__("Нічого не знайдено")}</div>`;
		this.$body.find(".hf-br-type-list").html(html);
		this.update_types_count();
	}

	update_types_count() {
		this.$body.find(".hf-br-type").each((_, el) => $(el).toggleClass("is-on", $(el).find("input")[0].checked));
		this.$body.find(".hf-br-types-count").text(`${this.selected.size} / ${this.types.length}`);
	}

	reset_count() {
		this.$body.find(".hf-br-count-text").addClass("hf-br-muted").text(__("Кількість документів: —"));
		this.counted = null;
	}

	args() {
		const v = this.values();
		return {
			period_from: v.period_from,
			period_to: v.period_to,
			organization: v.organization || null,
			document_types: JSON.stringify([...this.selected]),
			scope: v.scope,
			on_error: v.on_error,
			restore_sequences: v.restore_sequences ? 1 : 0,
		};
	}

	count() {
		const a = this.args();
		return frappe
			.call({
				method: beeone_app.batch_reposting.API + "count_documents",
				args: { period_from: a.period_from, period_to: a.period_to, organization: a.organization, document_types: a.document_types, scope: a.scope },
				btn: this.$body.find(".hf-br-count"),
			})
			.then((r) => {
				const n = (r.message || {}).count || 0;
				this.counted = n;
				this.$body
					.find(".hf-br-count-text")
					.removeClass("hf-br-muted")
					.html(`${__("Буде перепроведено")} <b>${n}</b> ${__("документів")}`);
				if ((r.message || {}).background) this.controls.background.set_value(1);
				return n;
			});
	}

	start() {
		if (this.running) return;
		const go = (n) => {
			frappe.confirm(`${__("Перепровести")} <b>${n}</b> ${__("документів")}?`, () => this.run(n));
		};
		this.counted == null ? this.count().then(go) : go(this.counted);
	}

	set_running(on) {
		this.running = on;
		Object.values(this.controls).forEach((c) => c.$input && c.$input.prop("disabled", on));
		this.$body.find(".hf-br-start, .hf-br-count").prop("disabled", on);
		this.$body.find(".hf-br-type input").prop("disabled", on);
		this.$body.toggleClass("is-running", on);
	}

	run(total) {
		this.save();
		this.set_running(true);
		this.$body.find(".hf-br-result").prop("hidden", true).empty();
		this.$body.find(".hf-br-progress").prop("hidden", false);
		this.started = Date.now();
		this.show_progress({ total, processed: 0, posted: 0, failed: 0 });
		this.poll();
		const v = this.values();
		frappe
			.call({
				method: beeone_app.batch_reposting.API + "run_reposting",
				args: { ...this.args(), background: v.background ? 1 : 0 },
			})
			.then((r) => {
				const res = r.message || {};
				if (!res.queued) this.finish(res);
				// queued: the poll ends it when the job reports done
			})
			.catch(() => this.stop_poll(true));
	}

	poll() {
		clearInterval(this.timer);
		this.timer = setInterval(() => {
			const secs = Math.round((Date.now() - this.started) / 1000);
			this.$body.find(".hf-br-time").text(`${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`);
			if (this.polling) return;
			this.polling = true;
			frappe
				.xcall(beeone_app.batch_reposting.API + "get_progress")
				.then((p) => {
					if (!p || !p.total) return;
					this.show_progress(p);
					if (p.done && p.result) this.finish(p.result);
				})
				.finally(() => (this.polling = false));
		}, 700);
	}

	stop_poll(failed) {
		clearInterval(this.timer);
		this.set_running(false);
		if (failed) this.$body.find(".hf-br-progress").addClass("is-failed");
	}

	show_progress(p) {
		const total = p.total || 0;
		const pct = total ? Math.min(100, Math.round((100 * (p.processed || 0)) / total)) : 0;
		this.$body.find(".hf-br-bar-fill").css("width", pct + "%");
		this.$body.find(".hf-br-pct").text(pct + "%");
		this.$body.find(".hf-br-processed").text(`${p.processed || 0} / ${total}`);
		this.$body.find(".hf-br-posted").text(p.posted || 0);
		this.$body.find(".hf-br-failed").text(p.failed || 0);
		this.$body
			.find(".hf-br-current")
			.html(p.current ? `${__("Зараз")}: ${this.esc(__(p.current.doctype))} <b>${this.esc(p.current.name)}</b>` : "");
	}

	finish(res) {
		if (!this.running) return;
		this.stop_poll(false);
		this.show_progress({ total: res.processed, processed: res.processed, posted: res.posted, failed: res.failed });
		this.$body.find(".hf-br-bar-fill").css("width", "100%");
		this.$body.find(".hf-br-progress").toggleClass("is-done", !res.failed).toggleClass("has-errors", !!res.failed);
		const secs = Math.round(res.seconds || 0);
		const rows = (res.errors || [])
			.map(
				(e) =>
					`<tr><td>${this.esc(__(e.document_type))}</td>` +
					`<td><a href="${this.esc(frappe.utils.get_form_link(e.document_type, e.document))}">${this.esc(e.document)}</a></td>` +
					`<td class="hf-br-msg">${this.esc(frappe.utils.html2text ? frappe.utils.html2text(e.message) : e.message)}</td></tr>`
			)
			.join("");
		this.$body
			.find(".hf-br-result")
			.prop("hidden", false)
			.html(
				`<div class="hf-br-summary ${res.failed ? "has-errors" : "is-ok"}">` +
					`<span class="hf-br-mark">${res.failed ? "!" : "✓"}</span>` +
					`<div><b>${res.failed ? __("Завершено з помилками") : __("Перепроведення завершено")}</b>` +
					`<div>${__("Оброблено")} ${res.processed}, ${__("проведено")} ${res.posted}, ${__("помилок")} ${res.failed}, ` +
					`${__("час")} ${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}</div></div></div>` +
					(rows
						? `<table class="hf-br-errors"><thead><tr><th>${__("Вид документа")}</th><th>${__("Документ")}</th><th>${__("Повідомлення")}</th></tr></thead><tbody>${rows}</tbody></table>`
						: "")
			);
	}
};
