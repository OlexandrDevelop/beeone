// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Page «Воронка продажів» (T-2803, docs/crm/робоче-місце-воронка.md): kanban of the open stages, list, the queue
// «Нерозібране» and the drawer of a lead. The page keeps no rules: every change is a server call that saves the Lead.
const LP = "beeone_app.crm.pipeline.";

frappe.pages["lead-pipeline"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Воронка продажів"),
		single_column: true,
	});
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	// T-2806: the page fills its window and never scrolls itself; only the columns, the table or the queue scroll.
	// One control row: the filters on the left, the totals as text and «Новий лід» on the right. No menu «…»: the page
	// refreshes itself after every change and on show, and the list of leads is in the CRM menu.
	$(wrapper).addClass("lp-fill");
	const root = $(`<div class="lead-pipeline">
		<div class="lp-toolbar">
			<div class="lp-filters">
				<div class="lp-views" role="tablist"></div>
				<input type="search" class="lp-search form-control" placeholder="${esc(__("Пошук"))}" title="${esc(__("Пошук: лід, контакт, телефон, e-mail, джерело"))}" aria-label="${esc(__("Пошук: лід, контакт, телефон, e-mail, джерело"))}">
				<select class="lp-source form-control"></select>
				<div class="lp-pills"></div>
			</div>
			<div class="lp-side">
				<div class="lp-kpi"></div>
				<button type="button" class="btn btn-primary btn-sm lp-new">${frappe.utils.icon("add", "xs")}<span>${esc(__("Новий лід"))}</span></button>
			</div>
		</div>
		<div class="lp-body"></div>
		<div class="lp-dropzones">
			<div class="lp-drop lp-drop-won" data-zone="won">${esc(__("Виграно"))}</div>
			<div class="lp-drop lp-drop-lost" data-zone="lost">${esc(__("Втрачено"))}</div>
		</div>
	</div>`).appendTo($(page.body));
	const body = root.find(".lp-body");
	const state = { view: "kanban", quick: "all", search: "", source: "", data: null, sort: { key: "created_on", dir: -1 }, selected: null };

	const VIEWS = [
		["kanban", __("Канбан")],
		["list", __("Список")],
		["unsorted", __("Нерозібране")],
	];
	const PILLS = [
		["all", __("Усі")],
		["mine", __("Мої")],
		["overdue", __("Прострочені")],
		["large", __("Великі")],
	];
	const LIGHTS = { green: __("Наступний крок заплановано"), yellow: __("Наступний крок сьогодні"), red: __("Прострочено або немає наступного кроку") };
	const KINDS = { call: __("Дзвінок"), meeting: __("Зустріч"), email: __("E-mail"), sms: __("SMS"), other: __("Примітка"), task: __("Завдання") };
	const STATES = {
		planned: __("Заплановано"), done: __("Виконано"), missed: __("Пропущено"), cancelled: __("Скасовано"),
		new: __("Нове"), in_progress: __("В роботі"),
	};
	const LEAD_STATUSES = { new: __("Новий"), in_progress: __("В роботі"), qualified: __("Кваліфікований"), converted: __("Перетворений"), lost: __("Втрачений") };

	const money = (v) => frappe.format(Number(v) || 0, { fieldtype: "Currency" });
	const count = (v) => Number(v || 0).toLocaleString("uk-UA");
	// date and time to the minute
	const when = (v) => (v ? frappe.datetime.str_to_user(v).replace(/(\d{1,2}:\d{2}):\d{2}(\.\d+)?$/, "$1") : "");

	// ---- toolbar ----

	const views = root.find(".lp-views");
	VIEWS.forEach(([id, label]) => {
		$(`<button type="button" class="lp-view" role="tab"></button>`)
			.attr("data-view", id)
			.append($("<span>").text(label))
			.append(id === "unsorted" ? $("<span class='lp-badge' data-count='unsorted'>") : null)
			.on("click", () => set_view(id))
			.appendTo(views);
	});
	const pills = root.find(".lp-pills");
	PILLS.forEach(([id, label]) => {
		$(`<button type="button" class="lp-pill"></button>`)
			.attr("data-quick", id)
			.attr("title", id === "overdue" ? __("Прострочено або немає наступного кроку") : null)
			.append($("<span>").text(label))
			.append($("<span class='lp-badge'>").attr("data-count", id))
			.on("click", () => {
				state.quick = id;
				refresh();
			})
			.appendTo(pills);
	});
	let search_timer = null;
	root.find(".lp-search").on("input", function () {
		clearTimeout(search_timer);
		const value = this.value;
		search_timer = setTimeout(() => {
			state.search = value;
			refresh();
		}, 300);
	});
	root.find(".lp-source").on("change", function () {
		state.source = this.value;
		refresh();
	});

	function set_view(id) {
		state.view = id;
		// the queue is read when it is opened; the board and the list share the data of get_board
		if (id === "unsorted") refresh();
		else render();
	}

	root.find(".lp-new").on("click", () => new_lead_dialog());

	// ---- data ----

	let refresh_no = 0;
	function refresh() {
		const mine = ++refresh_no;
		const args = { search: state.search, source: state.source, quick: state.quick };
		const calls = [frappe.xcall(LP + "get_board", args)];
		if (state.view === "unsorted") calls.push(frappe.xcall(LP + "get_unsorted", { search: state.search, source: state.source }));
		return Promise.all(calls).then(([data, unsorted]) => {
			if (mine !== refresh_no) return;
			state.data = data;
			if (unsorted) state.unsorted = unsorted;
			render();
		});
	}

	function render() {
		const data = state.data;
		if (!data) return;
		views.find(".lp-view").each(function () {
			$(this).toggleClass("is-active", $(this).attr("data-view") === state.view).attr("aria-selected", $(this).attr("data-view") === state.view);
		});
		pills.find(".lp-pill").each(function () {
			$(this).toggleClass("is-active", $(this).attr("data-quick") === state.quick);
		});
		root.find("[data-count]").each(function () {
			const key = $(this).attr("data-count");
			const value = (data.counts || {})[key] || 0;
			$(this).text(count(value)).toggleClass("is-zero", !value);
		});
		root.find(".lp-pill[data-quick='large']").attr(
			"title",
			data.large_threshold ? __("Сума від {0} (75-й процентиль відкритих лідів)", [money(data.large_threshold)]) : __("Немає лідів із сумою")
		);
		root.find(".lp-pill[data-quick='overdue'] .lp-badge").toggleClass("is-danger", !!data.counts.overdue);
		render_sources(data.sources || []);
		render_kpi(data.kpi);
		pills.toggle(state.view !== "unsorted");
		root.find(".lp-kpi").toggle(state.view !== "unsorted");
		root.find(".lp-new").toggle(!!data.can_create);
		if (state.view === "kanban") render_kanban(data);
		else if (state.view === "list") render_list(data);
		else render_unsorted(state.unsorted || []);
	}

	function render_sources(sources) {
		const select = root.find(".lp-source");
		if (select.data("filled")) return;
		select.empty().append($("<option value=''>").text(__("Усі джерела")));
		sources.forEach((s) => select.append($("<option>").attr("value", s.name).text(s.title || s.name)));
		select.data("filled", 1);
	}

	// Ukrainian plural: 1 лід, 2–4 ліди, 5+ лідів
	function plural(n, one, few, many) {
		const ten = n % 10, hundred = n % 100;
		if (ten === 1 && hundred !== 11) return one;
		if (ten >= 2 && ten <= 4 && (hundred < 12 || hundred > 14)) return few;
		return many;
	}

	// the totals as one line of text: «19 лідів · ₴ 785 500 · прогноз ₴ 333 425 · цикл 15 дн.»; the full name is the hint
	function render_kpi(kpi) {
		const area = root.find(".lp-kpi").empty();
		const whole = (v) => format_currency(Math.round(Number(v) || 0), undefined, 0);
		const n = Number(kpi.open_count) || 0;
		const cycle = kpi.avg_cycle_days === null || kpi.avg_cycle_days === undefined ? "—" : Number(kpi.avg_cycle_days).toLocaleString("uk-UA");
		const items = [
			["open_count", __("Відкритих лідів"), "", `${count(n)} ${plural(n, __("лід"), __("ліди"), __("лідів"))}`],
			["amount", __("Сума воронки"), "", whole(kpi.amount)],
			["weighted", __("Зважений прогноз"), __("прогноз"), whole(kpi.weighted)],
			["avg_cycle_days", __("Середній цикл від створення до виграшу, дн."), __("цикл"), `${cycle} ${__("дн.")}`],
		];
		items.forEach(([id, title, prefix, value], i) => {
			if (i) $("<span class='lp-kpi-sep' aria-hidden='true'>").text("·").appendTo(area);
			const item = $("<span class='lp-kpi-item'>").attr("data-kpi", id).attr("title", title).appendTo(area);
			if (prefix) $("<span class='lp-kpi-label'>").text(prefix + " ").appendTo(item);
			$("<span class='lp-kpi-value'>").html(value).appendTo(item);
		});
	}

	// ---- card ----

	function light_dot(card) {
		const step = card.next_step;
		const title = LIGHTS[card.light] + (step ? `: ${step.subject} — ${when(step.at)}` : "");
		return $(`<button type="button" class="lp-light"></button>`)
			.attr("data-light", card.light)
			.attr("title", title)
			.attr("aria-label", title)
			.on("click", (e) => {
				e.stopPropagation();
				next_step_dialog(card);
			});
	}

	function make_card(card) {
		const el = $(`<div class="lp-card" draggable="true" tabindex="0"></div>`).attr("data-lead", card.name);
		const head = $("<div class='lp-card-head'>").appendTo(el);
		$("<div class='lp-card-title'>").text(card.lead_name).appendTo(head);
		light_dot(card).appendTo(head);
		const who = card.counterparty_name || (card.is_company ? card.contact_name : "") || card.phone || card.email;
		if (who) $("<div class='lp-card-sub'>").text(who).appendTo(el);
		const meta = $("<div class='lp-card-meta'>").appendTo(el);
		$("<span class='lp-card-amount'>").html(money(card.expected_amount)).appendTo(meta);
		const origin = card.utm_source ? `${card.utm_source}${card.utm_campaign ? " / " + card.utm_campaign : ""}` : card.source_title;
		if (origin) $("<span class='lp-tag'>").text(origin).attr("title", __("Джерело")).appendTo(meta);
		if (card.existing_client) $("<span class='lp-tag lp-tag-client'>").text(__("Наявний клієнт")).appendTo(meta);
		const foot = $("<div class='lp-card-foot'>").appendTo(el);
		const step = card.next_step;
		$("<span class='lp-card-step'>")
			.attr("data-light", card.light)
			.text(step ? `${step.subject} · ${when(step.at)}` : __("Немає наступного кроку"))
			.appendTo(foot);
		$("<span class='lp-avatar'>").text(card.initials || "?").attr("title", card.responsible_name).appendTo(foot);
		el.on("click", () => open_drawer(card.name));
		el.on("keydown", (e) => {
			if (e.key === "Enter") open_drawer(card.name);
		});
		el.on("dragstart", (e) => {
			e.originalEvent.dataTransfer.setData("text/plain", card.name);
			e.originalEvent.dataTransfer.effectAllowed = "move";
			state.dragging = { card, from: el.parent(), next: el.next() };
			el.addClass("is-dragging");
			root.addClass("is-dragging");
		});
		el.on("dragend", () => {
			el.removeClass("is-dragging");
			root.removeClass("is-dragging");
			root.find(".is-over").removeClass("is-over");
		});
		return el;
	}

	// ---- kanban ----

	function render_kanban(data) {
		body.empty();
		const board = $("<div class='lp-board'>").appendTo(body);
		if (!data.columns.length) {
			$("<div class='lp-empty'>").text(__("Немає відкритих етапів воронки")).appendTo(body);
			return;
		}
		data.columns.forEach((col) => {
			const column = $("<div class='lp-column'>").attr("data-stage", col.name).appendTo(board);
			if (col.color) column.css("--lp-stage", col.color);
			const head = $("<div class='lp-column-head'>").appendTo(column);
			const title = $("<div class='lp-column-title'>").appendTo(head);
			$("<span class='lp-column-name'>").text(col.title).appendTo(title);
			$("<span class='lp-badge'>").text(count(col.count)).appendTo(title);
			const sub = $("<div class='lp-column-sub'>").appendTo(head);
			$("<span>").html(money(col.amount)).appendTo(sub);
			$("<span>").text(`${Number(col.probability || 0).toLocaleString("uk-UA")} %`).attr("title", __("Ймовірність")).appendTo(sub);
			$("<div class='lp-share'><span></span></div>")
				.attr("title", __("Частка суми воронки: {0} %", [Math.round(col.share)]))
				.find("span")
				.css("width", `${Math.min(col.share, 100)}%`)
				.end()
				.appendTo(head);
			const list = $("<div class='lp-column-cards'>").appendTo(column);
			data.cards.filter((c) => c.stage === col.name).forEach((c) => make_card(c).appendTo(list));
			column.on("dragover", (e) => {
				if (!state.dragging) return;
				e.preventDefault();
				column.addClass("is-over");
			});
			column.on("dragleave", (e) => {
				if (!column[0].contains(e.originalEvent.relatedTarget)) column.removeClass("is-over");
			});
			column.on("drop", (e) => {
				e.preventDefault();
				column.removeClass("is-over");
				const drag = state.dragging;
				state.dragging = null;
				if (!drag || drag.card.stage === col.name) return;
				const el = body.find(`.lp-card[data-lead="${CSS.escape(drag.card.name)}"]`);
				el.appendTo(list);
				move(drag, col.name, null, el);
			});
		});
	}

	// put the card back where it was (server refused the change)
	function rollback(drag, el) {
		if (!el || !el.length) return;
		if (drag.next && drag.next.length && drag.next.parent().is(drag.from)) el.insertBefore(drag.next);
		else el.appendTo(drag.from);
	}

	function move(drag, stage, lost_reason, el) {
		frappe.call({
			method: LP + "move_lead",
			args: { lead: drag.card.name, stage: stage, lost_reason: lost_reason },
			freeze: !el,
			callback: (r) => {
				const m = r.message || {};
				if (m.status === "converted") frappe.show_alert({ message: __("Лід перетворено на контрагента"), indicator: "green" });
				else if (m.status === "lost") frappe.show_alert({ message: __("Лід закрито як втрачений"), indicator: "orange" });
				refresh();
			},
			error: () => {
				rollback(drag, el);
				frappe.show_alert({ message: __("Етап не змінено"), indicator: "red" });
			},
		});
	}

	root.find(".lp-drop").each(function () {
		const zone = $(this);
		zone.on("dragover", (e) => {
			if (!state.dragging) return;
			e.preventDefault();
			zone.addClass("is-over");
		});
		zone.on("dragleave", () => zone.removeClass("is-over"));
		zone.on("drop", (e) => {
			e.preventDefault();
			zone.removeClass("is-over");
			root.removeClass("is-dragging");
			const drag = state.dragging;
			state.dragging = null;
			if (!drag) return;
			if (zone.attr("data-zone") === "won") win(drag);
			else lose(drag);
		});
	});

	function win(drag) {
		if (!state.data.won_stage) {
			frappe.msgprint(__("Не знайдено етап воронки „Виграно“"));
			return;
		}
		frappe.confirm(__("Перетворити ліда «{0}» на контрагента?", [esc(drag.card.lead_name)]), () => move(drag, state.data.won_stage, null, null));
	}

	function reason_dialog(title, action) {
		const reasons = (state.data && state.data.lost_reasons) || [];
		const dialog = new frappe.ui.Dialog({
			title: title,
			fields: [
				{ fieldtype: "Select", fieldname: "preset", label: __("Типова причина"), options: [""].concat(reasons) },
				{ fieldtype: "Data", fieldname: "reason", label: __("Причина втрати"), description: __("Або опишіть своїми словами") },
			],
			primary_action_label: __("Зберегти"),
			primary_action: (v) => {
				const reason = (v.reason || v.preset || "").trim();
				if (!reason) {
					frappe.msgprint(__("Вкажіть причину втрати"));
					return;
				}
				dialog.hide();
				action(reason);
			},
		});
		dialog.show();
	}

	function lose(drag) {
		if (!state.data.lost_stage) {
			frappe.msgprint(__("Не знайдено етап воронки „Втрачено“"));
			return;
		}
		reason_dialog(__("Втрачено: {0}", [esc(drag.card.lead_name)]), (reason) => move(drag, state.data.lost_stage, reason, null));
	}

	// ---- list ----

	const LIST_COLUMNS = [
		["lead_name", __("Лід")],
		["stage_title", __("Етап")],
		["expected_amount", __("Сума")],
		["contact", __("Контакт")],
		["next_at", __("Наступний крок")],
		["responsible_name", __("Відповідальний")],
	];

	function sort_value(card, key) {
		if (key === "contact") return (card.phone || card.email || "").toLowerCase();
		if (key === "next_at") return card.next_step ? card.next_step.at : "";
		if (key === "expected_amount") return Number(card.expected_amount) || 0;
		return String(card[key] || "").toLowerCase();
	}

	function render_list(data) {
		body.empty();
		const wrap = $("<div class='lp-table-wrap'>").appendTo(body);
		const table = $("<table class='lp-table'><thead><tr></tr></thead><tbody></tbody></table>").appendTo(wrap);
		const head = table.find("thead tr");
		LIST_COLUMNS.forEach(([key, label]) => {
			const th = $("<th>").attr("data-sort", key).text(label).appendTo(head);
			if (key === "expected_amount") th.addClass("lp-num");
			if (state.sort.key === key) th.addClass(state.sort.dir > 0 ? "is-asc" : "is-desc");
			th.on("click", () => {
				state.sort = { key, dir: state.sort.key === key ? -state.sort.dir : 1 };
				render_list(data);
			});
		});
		const { key, dir } = state.sort;
		const cards = data.cards.slice().sort((a, b) => {
			const x = key === "created_on" ? a.created_on || "" : sort_value(a, key);
			const y = key === "created_on" ? b.created_on || "" : sort_value(b, key);
			return x < y ? -dir : x > y ? dir : 0;
		});
		const tbody = table.find("tbody");
		cards.forEach((card) => {
			const tr = $("<tr tabindex='0'>").attr("data-lead", card.name).appendTo(tbody);
			$("<td>").append($("<div class='lp-cell-title'>").text(card.lead_name)).append(card.existing_client ? $("<span class='lp-tag lp-tag-client'>").text(__("Наявний клієнт")) : null).appendTo(tr);
			$("<td>").append($("<span class='lp-stage-dot'>").css("--lp-stage", card.stage_color || "")).append($("<span>").text(card.stage_title)).appendTo(tr);
			$("<td class='lp-num'>").html(money(card.expected_amount)).appendTo(tr);
			$("<td>").text([card.phone, card.email].filter(Boolean).join(" · ")).appendTo(tr);
			const step = $("<div class='lp-step-cell'>").appendTo($("<td>").appendTo(tr));
			light_dot(card).appendTo(step);
			$("<span>").text(card.next_step ? `${card.next_step.subject} · ${when(card.next_step.at)}` : __("Немає")).appendTo(step);
			$("<td>").text(card.responsible_name).appendTo(tr);
			tr.on("click", () => open_drawer(card.name));
			tr.on("keydown", (e) => {
				if (e.key === "Enter") open_drawer(card.name);
			});
		});
		if (!cards.length) $("<div class='lp-empty'>").text(__("Немає лідів за відбором")).appendTo(body);
	}

	// ---- «Нерозібране» ----

	function render_unsorted(rows) {
		body.empty();
		if (!rows.length) {
			$("<div class='lp-empty'>").text(__("Нерозібраних звернень немає")).appendTo(body);
			return;
		}
		if (!rows.some((r) => r.name === state.selected)) state.selected = rows[0].name;
		const split = $("<div class='lp-inbox'>").appendTo(body);
		const list = $("<div class='lp-inbox-list'>").appendTo(split);
		const detail = $("<div class='lp-inbox-detail'>").appendTo(split);
		rows.forEach((row) => {
			const item = $("<button type='button' class='lp-inbox-item'>").attr("data-lead", row.name).toggleClass("is-active", row.name === state.selected).appendTo(list);
			$("<div class='lp-inbox-title'>").text(row.lead_name).appendTo(item);
			$("<div class='lp-inbox-sub'>").text([row.phone || row.email, row.utm_source || row.source_title].filter(Boolean).join(" · ")).appendTo(item);
			$("<div class='lp-inbox-time'>").text(when(row.created_on)).appendTo(item);
			item.on("click", () => {
				state.selected = row.name;
				render_unsorted(rows);
			});
		});
		render_inbox_detail(detail, rows.find((r) => r.name === state.selected));
	}

	function pairs(target, items) {
		const dl = $("<dl class='lp-pairs'>").appendTo(target);
		items.forEach(([label, value]) => {
			if (!value) return;
			$("<dt>").text(label).appendTo(dl);
			$("<dd>").text(value).appendTo(dl);
		});
		return dl;
	}

	function render_inbox_detail(detail, row) {
		detail.empty();
		if (!row) return;
		$("<h3 class='lp-h'>").text(row.lead_name).appendTo(detail);
		const actions = $("<div class='lp-actions'>").appendTo(detail);
		$("<button class='btn btn-primary btn-sm'>").text(__("Взяти в роботу")).on("click", () => {
			frappe.xcall(LP + "take_in_work", { lead: row.name }).then(() => {
				frappe.show_alert({ message: __("Лід взято в роботу"), indicator: "green" });
				refresh();
			});
		}).appendTo(actions);
		$("<button class='btn btn-default btn-sm'>").text(__("Об'єднати з наявним лідом")).on("click", () => merge_dialog(row)).appendTo(actions);
		$("<button class='btn btn-default btn-sm'>").text(__("Відхилити")).on("click", () => {
			reason_dialog(__("Відхилити звернення"), (reason) =>
				frappe.xcall(LP + "reject_lead", { lead: row.name, reason }).then(() => refresh())
			);
		}).appendTo(actions);
		$("<button class='btn btn-default btn-sm'>").text(__("Відкрити")).on("click", () => open_drawer(row.name)).appendTo(actions);

		$("<h4 class='lp-h4'>").text(__("Дані форми")).appendTo(detail);
		pairs(detail, [
			[__("Контактна особа"), row.contact_name],
			[__("Телефон"), row.phone],
			[__("E-mail"), row.email],
			[__("Потреба"), row.interest],
			[__("Коментар"), row.comment],
			[__("Отримано"), when(row.created_on)],
		]);
		if (row.raw_data) {
			let raw = row.raw_data;
			try {
				raw = Object.entries(JSON.parse(raw)).map(([k, v]) => `${k}: ${v}`).join("\n");
			} catch (e) {
				// the journal keeps the text as it came
			}
			$("<pre class='lp-raw'>").text(raw).appendTo(detail);
		}
		$("<h4 class='lp-h4'>").text(__("Джерело та маркетинг")).appendTo(detail);
		pairs(detail, [
			[__("Джерело"), row.source_title],
			["utm_source", row.utm_source],
			["utm_medium", row.utm_medium],
			["utm_campaign", row.utm_campaign],
			["utm_term", row.utm_term],
			["utm_content", row.utm_content],
			[__("Сторінка заявки"), row.landing_page],
			[__("Звідки перейшов"), row.referrer],
		]);
		$("<h4 class='lp-h4'>").text(__("Повторні звернення")).appendTo(detail);
		if (!row.repeats.length) $("<div class='lp-muted'>").text(__("Немає")).appendTo(detail);
		row.repeats.forEach((r) => {
			const item = $("<div class='lp-feed-item'>").appendTo(detail);
			$("<div class='lp-feed-head'>").text(`${r.subject} · ${when(r.start_at)}`).appendTo(item);
			if (r.result) $("<div class='lp-feed-text'>").text(r.result).appendTo(item);
		});
	}

	function merge_dialog(row) {
		frappe.xcall(LP + "get_duplicates", { lead: row.name }).then((found) => {
			if (!found.length) {
				frappe.msgprint(__("Лідів з тим самим телефоном або e-mail не знайдено"));
				return;
			}
			const dialog = new frappe.ui.Dialog({
				title: __("Об'єднати з наявним лідом"),
				fields: [
					{
						fieldtype: "Select",
						fieldname: "target",
						label: __("Лід"),
						reqd: 1,
						options: found.map((d) => ({ value: d.name, label: `${d.lead_name} (${d.code || d.name}) — ${LEAD_STATUSES[d.status] || d.status}` })),
						default: found[0].name,
					},
				],
				primary_action_label: __("Об'єднати"),
				primary_action: (v) => {
					frappe.xcall(LP + "merge_lead", { lead: row.name, target: v.target }).then(() => {
						dialog.hide();
						frappe.show_alert({ message: __("Звернення об'єднано"), indicator: "green" });
						refresh();
					});
				},
			});
			dialog.show();
		});
	}

	// ---- next step ----

	function next_step_dialog(card) {
		const step = card.next_step;
		const fields = [];
		if (step) {
			fields.push({ fieldtype: "HTML", fieldname: "current", options: `<div class="lp-muted">${esc(__("Поточний крок"))}: <b>${esc(step.subject)}</b> — ${esc(when(step.at))}</div>` });
			if (step.kind === "task") {
				fields.push({ fieldtype: "Check", fieldname: "close", label: __("Виконано") });
				fields.push({ fieldtype: "Small Text", fieldname: "result", label: __("Результат"), depends_on: "eval:doc.close" });
			}
		}
		fields.push({ fieldtype: "Section Break", label: __("Новий крок") });
		fields.push({ fieldtype: "Data", fieldname: "subject", label: __("Тема") });
		fields.push({ fieldtype: "Datetime", fieldname: "due_date", label: __("Строк"), default: frappe.datetime.add_days(frappe.datetime.now_datetime(), 1) });
		const dialog = new frappe.ui.Dialog({
			title: __("Наступний крок: {0}", [esc(card.lead_name)]),
			fields: fields,
			primary_action_label: __("Зберегти"),
			primary_action: (v) => {
				frappe
					.xcall(LP + "set_next_step", {
						lead: card.name,
						subject: v.subject || null,
						due_date: v.subject ? v.due_date : null,
						close_task: v.close && step ? step.name : null,
						result: v.result || null,
					})
					.then(() => {
						dialog.hide();
						refresh();
						if (drawer.lead === card.name) load_drawer(card.name);
					});
			},
		});
		dialog.show();
	}

	// ---- new lead ----

	function new_lead_dialog() {
		const data = state.data || {};
		const dialog = new frappe.ui.Dialog({
			title: __("Новий лід"),
			fields: [
				{ fieldtype: "Data", fieldname: "lead_name", label: __("Найменування"), reqd: 1 },
				{ fieldtype: "Check", fieldname: "is_company", label: __("Це компанія") },
				{ fieldtype: "Data", fieldname: "contact_name", label: __("Контактна особа") },
				{ fieldtype: "Data", fieldname: "phone", label: __("Телефон"), options: "Phone" },
				{ fieldtype: "Data", fieldname: "email", label: __("E-mail"), options: "Email" },
				{ fieldtype: "Column Break" },
				{ fieldtype: "Currency", fieldname: "expected_amount", label: __("Очікувана сума") },
				{ fieldtype: "Select", fieldname: "stage", label: __("Етап"), options: (data.columns || []).map((c) => ({ value: c.name, label: c.title })), default: ((data.columns || [])[0] || {}).name },
				{ fieldtype: "Link", fieldname: "source", label: __("Джерело залучення"), options: "Lead Source", reqd: 1, get_query: () => ({ filters: { is_inactive: 0 } }) },
				{ fieldtype: "Link", fieldname: "responsible", label: __("Відповідальний"), options: "Employee", default: data.employee || "" },
			],
			primary_action_label: __("Створити"),
			primary_action: (v) => {
				frappe.xcall(LP + "create_lead", v).then((name) => {
					dialog.hide();
					frappe.show_alert({ message: __("Лід створено"), indicator: "green" });
					refresh();
					open_drawer(name);
				});
			},
		});
		dialog.show();
	}

	// ---- drawer ----

	const drawer = { lead: null, el: null };
	const PASSPORT = [
		["lead_name", __("Найменування"), "Data"],
		["contact_name", __("Контактна особа"), "Data"],
		["main_phone", __("Телефон"), "Data"],
		["main_email", __("E-mail"), "Data"],
		["expected_amount", __("Очікувана сума"), "Currency"],
		["expected_close_date", __("Очікувана дата угоди"), "Date"],
		["source", __("Джерело залучення"), "Link", "Lead Source"],
		["responsible", __("Відповідальний"), "Link", "Employee"],
		["interest", __("Продукт / потреба"), "Small Text"],
		["comment", __("Коментар"), "Small Text"],
	];

	function open_drawer(lead) {
		if (!drawer.el) {
			drawer.el = $(`<div class="lp-drawer-backdrop"></div><aside class="lp-drawer" role="dialog" aria-modal="true"></aside>`).appendTo(root);
			drawer.el.filter(".lp-drawer-backdrop").on("click", close_drawer);
		}
		drawer.lead = lead;
		root.addClass("has-drawer");
		$(document).off("keydown.lead_pipeline").on("keydown.lead_pipeline", (e) => {
			if (e.key === "Escape" && !$(".modal.show").length) close_drawer();
		});
		load_drawer(lead);
	}

	function close_drawer() {
		drawer.lead = null;
		root.removeClass("has-drawer");
		$(document).off("keydown.lead_pipeline");
	}

	function load_drawer(lead) {
		const panel = root.find(".lp-drawer").empty().append($("<div class='lp-muted'>").text(__("Завантаження…")));
		frappe.xcall(LP + "get_lead", { lead }).then((d) => {
			if (drawer.lead !== lead) return;
			render_drawer(panel.empty(), d);
		});
	}

	function render_drawer(panel, d) {
		const card = d.card || {};
		const head = $("<div class='lp-drawer-head'>").appendTo(panel);
		const title = $("<div>").appendTo(head);
		$("<div class='lp-drawer-code'>").text(`${card.code || ""} · ${LEAD_STATUSES[d.status] || d.status}`).appendTo(title);
		$("<h3 class='lp-h'>").text(card.lead_name || "").appendTo(title);
		const stage = $("<div class='lp-drawer-stage'>").appendTo(title);
		$("<span class='lp-stage-dot'>").css("--lp-stage", card.stage_color || "").appendTo(stage);
		$("<span>").text(card.stage_title || "").appendTo(stage);
		if (card.existing_client) $("<span class='lp-tag lp-tag-client'>").text(__("Наявний клієнт")).appendTo(stage);
		if (d.lost_reason) $("<span class='lp-tag'>").text(d.lost_reason).appendTo(stage);
		$("<button type='button' class='lp-close' aria-label='Esc'>×</button>").on("click", close_drawer).appendTo(head);

		// quick actions
		const actions = $("<div class='lp-actions'>").appendTo(panel);
		if (card.name && d.status !== "converted" && d.status !== "lost") {
			light_dot(card).addClass("lp-light-lg").appendTo(actions);
		}
		if (d.can_convert) {
			$("<button class='btn btn-primary btn-sm'>").text(__("Перетворити на контрагента")).on("click", () => {
				frappe.confirm(__("Перетворити ліда «{0}» на контрагента?", [esc(card.lead_name)]), () => {
					frappe.xcall("beeone_app.crm.doctype.lead.lead.convert_to_counterparty", { lead: card.name }).then(() => {
						frappe.show_alert({ message: __("Лід перетворено на контрагента"), indicator: "green" });
						refresh();
						load_drawer(card.name);
					});
				});
			}).appendTo(actions);
		}
		if (d.can_order) {
			$("<button class='btn btn-default btn-sm'>").text(__("Створити замовлення покупця")).on("click", () => {
				frappe.new_doc("Customer Order", { counterparty: d.counterparty });
			}).appendTo(actions);
		}
		$("<button class='btn btn-default btn-sm'>").text(__("Відкрити повну форму ліда")).on("click", () => frappe.set_route("Form", "Lead", card.name)).appendTo(actions);

		if (d.counterparty) {
			const box = $("<div class='lp-section lp-debt'>").appendTo(panel);
			$("<a>").attr("href", `/app/counterparty/${encodeURIComponent(d.counterparty)}`).text(card.counterparty_name || d.counterparty).appendTo(box);
			if (d.debt !== null && d.debt !== undefined) {
				$("<span>").html(` · ${esc(__("Борг покупця"))}: <b>${money(d.debt)}</b>`).appendTo(box);
			}
		}

		// passport
		const passport = $("<div class='lp-section'>").appendTo(panel);
		$("<h4 class='lp-h4'>").text(__("Паспорт")).appendTo(passport);
		const grid = $("<div class='lp-passport'>").appendTo(passport);
		PASSPORT.forEach(([field, label, fieldtype, options]) => {
			if (field === "contact_name" && !d.is_company) return;
			const cell = $("<div class='lp-field'>").appendTo(grid);
			if (fieldtype === "Small Text") cell.addClass("lp-field-wide");
			let original = d.values[field];
			let loading = true;
			const control = frappe.ui.form.make_control({
				parent: cell,
				df: {
					fieldtype,
					fieldname: field,
					label,
					options,
					read_only: d.can_write ? 0 : 1,
					change: () => {
						if (loading) return;
						const value = control.get_value();
						if ((value || "") === (original || "") || (fieldtype === "Currency" && Number(value || 0) === Number(original || 0))) return;
						frappe.call({
							method: LP + "update_lead",
							args: { lead: card.name, field, value },
							callback: () => {
								original = value;
								frappe.show_alert({ message: __("Збережено"), indicator: "green" }, 2);
								refresh();
							},
							error: () => {
								loading = true;
								control.set_value(original).then(() => (loading = false));
							},
						});
					},
				},
				render_input: true,
			});
			control.refresh();
			// the text control sets 150px inline: a compact passport
			if (fieldtype === "Small Text" && control.$input) control.$input.css("height", "64px");
			Promise.resolve(control.set_value(original)).then(() => (loading = false));
		});

		// marketing
		const mk = d.marketing || {};
		const marketing = $("<div class='lp-section'>").appendTo(panel);
		$("<h4 class='lp-h4'>").text(__("Джерело та маркетинг")).appendTo(marketing);
		const channels = { form: __("Форма на сайті"), webhook: __("Вебхук"), meta: __("Facebook / Instagram") };
		const dl = pairs(marketing, [
			[__("Канал надходження"), channels[mk.capture_channel] || (mk.capture_channel ? mk.capture_channel : __("Введено вручну"))],
			[__("Форма заявок"), mk.capture_form],
			["utm_source", mk.utm_source],
			["utm_medium", mk.utm_medium],
			["utm_campaign", mk.utm_campaign],
			["utm_term", mk.utm_term],
			["utm_content", mk.utm_content],
			[__("Сторінка заявки"), mk.landing_page],
			[__("Звідки перейшов"), mk.referrer],
		]);
		dl.addClass("lp-pairs-compact");

		// composer
		if (d.can_write || d.status === "converted") {
			const composer = $("<div class='lp-section lp-composer'>").appendTo(panel);
			const tabs = $("<div class='lp-tabs' role='tablist'>").appendTo(composer);
			const text = $("<textarea class='form-control' rows='3'>").attr("placeholder", __("Текст запису")).appendTo(composer);
			const due_wrap = $("<div class='lp-composer-due'>").appendTo(composer);
			const due = frappe.ui.form.make_control({
				parent: due_wrap,
				df: { fieldtype: "Datetime", fieldname: "due", label: __("Строк") },
				render_input: true,
			});
			due.refresh();
			due.set_value(frappe.datetime.add_days(frappe.datetime.now_datetime(), 1));
			let kind = "note";
			[["note", __("Примітка")], ["task", __("Завдання")], ["call", __("Дзвінок")]].forEach(([id, label]) => {
				$("<button type='button' class='lp-tab' role='tab'>").attr("data-kind", id).text(label).on("click", () => {
					kind = id;
					tabs.find(".lp-tab").removeClass("is-active");
					tabs.find(`[data-kind='${id}']`).addClass("is-active");
					due_wrap.toggle(id === "task");
				}).appendTo(tabs);
			});
			tabs.find("[data-kind='note']").addClass("is-active");
			due_wrap.hide();
			$("<button class='btn btn-primary btn-sm'>").text(__("Записати")).on("click", () => {
				frappe
					.xcall(LP + "add_activity", { lead: card.name, kind, text: text.val(), due_date: kind === "task" ? due.get_value() : null })
					.then(() => {
						refresh();
						load_drawer(card.name);
					});
			}).appendTo(composer);
		}

		// feed
		const feed = $("<div class='lp-section'>").appendTo(panel);
		$("<h4 class='lp-h4'>").text(__("Стрічка активностей")).appendTo(feed);
		if (!d.feed.length) $("<div class='lp-muted'>").text(__("Подій і завдань ще немає")).appendTo(feed);
		d.feed.forEach((r) => {
			const item = $("<div class='lp-feed-item'>").attr("data-kind", r.kind).appendTo(feed);
			const top = $("<div class='lp-feed-head'>").appendTo(item);
			$("<span class='lp-feed-kind'>").text(KINDS[r.kind] || r.kind).appendTo(top);
			$("<a>").attr("href", `/app/${frappe.router.slug(r.doctype)}/${encodeURIComponent(r.name)}`).text(r.subject).appendTo(top);
			$("<span class='lp-feed-time'>").text(`${when(r.at)} · ${STATES[r.state] || r.state}${r.who ? " · " + r.who : ""}`).appendTo(top);
			if (r.text) $("<div class='lp-feed-text'>").text(r.text).appendTo(item);
		});
	}

	wrapper.lead_pipeline = { state, refresh, open_drawer, close_drawer };
	refresh();
};

frappe.pages["lead-pipeline"].on_page_show = function (wrapper) {
	if (wrapper.lead_pipeline && wrapper.lead_pipeline.state.data) wrapper.lead_pipeline.refresh();
};
