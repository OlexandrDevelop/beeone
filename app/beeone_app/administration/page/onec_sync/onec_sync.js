// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// «Обмін з 1С» (docs/інтеграції/обмін-з-1С.md): стан обміну, питання (змінено в BeeOne, закритий період, помилки) з
// «Застосувати» / «Пропустити», журнал пакетів, налаштування (увімкнення, ключ, файл стану, рядок запуску для
// Планувальника завдань Windows). Методи — beeone_app.migration.utp.sync.
const OS = "beeone_app.migration.utp.sync.";

const OS_ICONS = {
	logo: '<svg viewBox="0 0 52 52"><defs><linearGradient id="osg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f59e0b"/><stop offset="1" stop-color="#2563eb"/></linearGradient></defs><rect x="3" y="3" width="46" height="46" rx="14" fill="url(#osg)"/><path d="M15 21h18l-5-5M37 31H19l5 5" fill="none" stroke="#fff" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
	refresh: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/></svg>',
	upload: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/></svg>',
	check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
	skip: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><path d="M4.9 4.9l14.2 14.2"/></svg>',
};
const OS_KIND = { conflict: ["Змінено в BeeOne", "warn"], closed_period: ["Закритий період", "info"], error: ["Помилка", "bad"] };
const OS_STATE = { open: ["Відкрите", "warn"], applied: ["Застосовано", "ok"], skipped: ["Пропущено", ""], superseded: ["Замінено новішим", ""] };
const OS_PACKET = { queued: ["В черзі", "info"], running: ["Завантажується", "info"], done: ["Готово", "ok"], partial: ["З питаннями", "warn"],
	failed: ["Помилка", "bad"] };

frappe.pages["onec_sync"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Обмін з 1С"), single_column: true });
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const dt = (v) => (v ? frappe.datetime.str_to_user(String(v).slice(0, 19)) : "—");
	const pill = (map, v) => { const [l, c] = map[v] || [v, ""]; return `<span class="os-pill ${c}">${esc(__(l))}</span>`; };
	const state = { info: null, tab: "issues", issue_state: "open", checked: new Set(), rows: [] };

	$(page.body).html(`<div class="os">
		<div class="os-hero"><div class="os-brand"><div class="os-logo">${OS_ICONS.logo}</div>
			<div><h2>${__("Обмін з 1С")}</h2><p>${__("Зміни з бази 1С переносяться в BeeOne за розкладом; те, що змінили в BeeOne, і закриті місяці чекають вашого рішення")}</p></div></div>
			<button class="os-btn os-upload">${OS_ICONS.upload}<span>${__("Завантажити пакет")}</span></button>
			<button class="os-btn ghost os-reload" title="${__("Оновити")}">${OS_ICONS.refresh}</button></div>
		<div class="os-kpis"></div>
		<div class="os-run"></div>
		<div class="os-tabs">
			<button class="os-tab" data-tab="issues">${__("Питання")}<i class="os-count"></i></button>
			<button class="os-tab" data-tab="packets">${__("Пакети")}</button>
			<button class="os-tab" data-tab="settings">${__("Налаштування")}</button></div>
		<div class="os-body"></div>
		<input type="file" class="os-file" accept=".zip" style="display:none">
	</div>`);
	const $os = $(page.body).find(".os");
	const $body = $os.find(".os-body");

	function load() {
		return frappe.xcall(OS + "overview").then((info) => {
			state.info = info;
			const m = info.mirror || {};
			const last = info.last_packet;
			$os.find(".os-kpis").html(`
				<div class="os-kpi ${info.enabled ? "ok" : "warn"}"><div class="l">${__("Обмін")}</div><div class="v">${info.enabled ? __("Увімкнено") : __("Вимкнено")}</div>
					<div class="s">${info.has_key ? __("ключ задано") : __("ключа немає")}</div></div>
				<div class="os-kpi ${last && last.status === "failed" ? "bad" : ""}"><div class="l">${__("Останній пакет")}</div><div class="v">${last ? dt(last.received_at) : "—"}</div>
					<div class="s">${last ? pill(OS_PACKET, last.status) : __("пакетів ще не було")}${info.queued ? " · " + __("в черзі {0}", [info.queued]) : ""}</div></div>
				<div class="os-kpi ${info.open_issues ? "warn" : "ok"}"><div class="l">${__("Відкриті питання")}</div><div class="v">${info.open_issues}</div>
					<div class="s">${info.open_issues ? __("потрібне ваше рішення") : __("усе перенесено")}</div></div>
				<div class="os-kpi ${m.exists ? "" : "bad"}"><div class="l">${__("Дзеркало 1С")}</div><div class="v">${m.exists ? (m.size / 1048576).toFixed(0) + " МБ" : __("немає")}</div>
					<div class="s">${m.exists ? __("пакетів влито: {0}", [m.packets || 0]) : __("потрібне початкове заповнення")}</div></div>`);
			render_run(info.run);
			$os.find(".os-count").text(info.open_issues || "");
			$os.find(".os-upload").toggle(!!info.is_admin);
			show(state.tab);
		});
	}

	// ---------------------------------------------------------------- the run of the 1C processing in parts
	// «отримано N з M» (надсилає обробка 1С) і «завантажено K з M» (сервер), оцінка часу; поки перенесення йде,
	// сторінка оновлюється сама кожні 10 с
	const eta_text = (sec) => {
		if (sec == null) return __("оцінка часу — після першої завантаженої частини");
		if (sec < 60) return __("залишилось менше хвилини");
		const min = Math.round(sec / 60);
		return min < 90 ? __("залишилось ≈ {0} хв", [min]) : __("залишилось ≈ {0} год {1} хв", [Math.floor(min / 60), min % 60]);
	};
	const hm = (v) => (v ? String(v).slice(11, 16) : "");
	function render_run(run) {
		const $run = $os.find(".os-run");
		clearTimeout(state.run_timer);
		if (!run) return $run.empty();
		const pct = (n) => Math.round((100 * n) / Math.max(run.parts, 1));
		const head = run.done
			? __("Перенесення з 1С завершено о {0}: {1} частин", [hm(run.finished_at), run.parts])
			: __("Перенесення з 1С: завантажено {0} з {1} частин", [run.processed, run.parts]);
		const sub = run.done
			? (run.failed ? __("з помилками: {0} — див. вкладку «Пакети»", [run.failed]) : __("усі частини завантажено"))
			: [run.received < run.parts ? __("обробка 1С надсилає: отримано {0} з {1}", [run.received, run.parts]) : __("усі частини отримано"),
				eta_text(run.eta_seconds), run.failed ? __("помилок: {0}", [run.failed]) : ""].filter(Boolean).join(" · ");
		$run.html(`<div class="os-run-card ${run.done ? (run.failed ? "bad" : "ok") : ""}">
			<div class="os-run-head"><b>${esc(head)}</b><span>${pct(run.processed)} %</span></div>
			<div class="os-run-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct(run.processed)}">
				<i class="rcv" style="width:${pct(run.received)}%"></i><i class="done" style="width:${pct(run.processed)}%"></i></div>
			<div class="os-run-sub">${esc(sub)}</div></div>`);
		if (!run.done) {
			state.run_timer = setTimeout(() => {
				// the page lives in a desktop window: refresh while it is shown (closed or hidden — wait)
				if ($os.is(":visible") && !document.hidden) load();
				else render_run(run);
			}, 10000);
		}
	}

	function show(tab) {
		state.tab = tab;
		state.checked.clear();
		$os.find(".os-tab").removeClass("on").filter(`[data-tab=${tab}]`).addClass("on");
		if (tab === "issues") return render_issues();
		if (tab === "packets") return render_packets();
		render_settings();
	}
	$os.find(".os-tabs").on("click", ".os-tab", (e) => show($(e.currentTarget).data("tab")));
	$os.find(".os-reload").on("click", () => load());

	// ---------------------------------------------------------------- issues
	function render_issues() {
		$body.html(`<div class="os-card"><div class="os-toolbar">
			<div class="os-seg">${[["open", __("Відкриті")], ["applied", __("Застосовані")], ["skipped", __("Пропущені")], ["", __("Усі")]].map(([v, l]) =>
				`<button data-v="${v}" class="${state.issue_state === v ? "on" : ""}">${l}</button>`).join("")}</div><span class="sp"></span>
			<button class="os-btn ok" data-act="apply" disabled>${OS_ICONS.check}<span>${__("Застосувати")}</span></button>
			<button class="os-btn" data-act="skip" disabled>${OS_ICONS.skip}<span>${__("Пропустити")}</span></button></div>
			<div class="os-scroll"><div class="os-empty">${__("Завантаження…")}</div></div></div>`);
		$body.find(".os-seg").on("click", "button", (e) => { state.issue_state = $(e.currentTarget).data("v"); render_issues(); });
		$body.find("[data-act]").on("click", (e) => resolve($(e.currentTarget).data("act")));
		frappe.xcall(OS + "issues", { state: state.issue_state }).then((rows) => {
			state.rows = rows;
			const $s = $body.find(".os-scroll");
			if (!rows.length) return $s.html(`<div class="os-empty"><b>${__("Питань немає")}</b>${__("Усі зміни з 1С перенесено автоматично")}</div>`);
			$s.html(`<table class="os-t"><thead><tr><th class="ck"><input type="checkbox" class="os-all"></th><th>${__("Об'єкт 1С")}</th><th>${__("Вид")}</th>
				<th>${__("Запис BeeOne")}</th><th>${__("Причина")}</th><th>${__("Стан")}</th><th>${__("Коли")}</th></tr></thead><tbody>${rows.map((r) => `<tr data-name="${esc(r.name)}">
				<td class="ck">${r.state === "open" ? `<input type="checkbox">` : ""}</td>
				<td><b>${esc(r.onec_title || r.onec_type)}</b><div class="sub">${esc(r.onec_type)}</div></td>
				<td>${pill(OS_KIND, r.kind)}</td>
				<td>${r.target_name ? `<a class="os-link" href="/app/${frappe.router.slug(r.target_doctype)}/${encodeURIComponent(r.target_name)}">${esc(r.target_name)}</a><div class="sub">${esc(__(r.target_doctype))}</div>` : "—"}</td>
				<td class="msg">${esc(r.message)}</td><td>${pill(OS_STATE, r.state)}</td><td class="sub">${dt(r.creation)}</td></tr>`).join("")}</tbody></table>`);
			const sync = () => {
				$body.find("[data-act]").prop("disabled", !state.checked.size);
			};
			$s.find("tbody input").on("change", (e) => {
				const name = $(e.target).closest("tr").data("name");
				e.target.checked ? state.checked.add(name) : state.checked.delete(name);
				sync();
			});
			$s.find(".os-all").on("change", (e) => {
				$s.find("tbody input").prop("checked", e.target.checked).trigger("change");
			});
		});
	}
	function resolve(action) {
		const names = [...state.checked];
		const go = () => frappe.call({ method: OS + "resolve", args: { names, action }, freeze: true, freeze_message: __("Застосування змін з 1С…") }).then((r) => {
			const res = r.message || {};
			if (res.errors && res.errors.length) {
				frappe.msgprint({ title: __("Виконано {0}, не вдалося {1}", [res.done || 0, res.errors.length]), indicator: "orange",
					message: res.errors.map((e) => `<div style="margin-bottom:6px"><b>${esc(e.title || e.issue)}</b><br>${esc(e.message)}</div>`).join("") });
			} else {
				frappe.show_alert({ message: __("Готово: {0}", [res.done]), indicator: "green" });
			}
			load();
		});
		if (action === "apply") {
			frappe.confirm(__("Застосувати зміни з 1С до {0} записів? Зміни, зроблені в BeeOne, буде перезаписано.", [names.length]), go);
		} else {
			go();
		}
	}

	// ---------------------------------------------------------------- packets
	function render_packets() {
		$body.html(`<div class="os-card"><div class="os-scroll"><div class="os-empty">${__("Завантаження…")}</div></div></div>`);
		frappe.xcall(OS + "packets").then((rows) => {
			const $s = $body.find(".os-scroll");
			if (!rows.length) return $s.html(`<div class="os-empty"><b>${__("Пакетів ще не було")}</b>${__("Налаштуйте запуск обробки 1С за розкладом на вкладці «Налаштування»")}</div>`);
			$s.html(`<table class="os-t"><thead><tr><th>${__("Пакет")}</th><th>${__("Отримано")}</th><th>${__("Стан")}</th><th class="r">${__("Об'єктів")}</th>
				<th class="r">${__("Довідники")}</th><th class="r">${__("Документи")}</th><th class="r">${__("Питання")}</th><th class="r">${__("Помилки")}</th><th></th></tr></thead>
				<tbody>${rows.map((r) => {
					const took = r.started_at && r.finished_at ? Math.round((new Date(r.finished_at) - new Date(r.started_at)) / 1000) : null;
					return `<tr><td><b>${esc(r.name)}</b><div class="sub">${r.part ? `${__("частина {0} з {1}", [r.part, r.parts])} · ` : ""}${esc(r.file_name)} · ${r.source === "manual" ? __("вручну") : __("з 1С")}</div></td>
					<td>${dt(r.received_at)}<div class="sub">${__("створено в 1С")} ${dt(r.created_in_1c)}</div></td>
					<td>${pill(OS_PACKET, r.status)}${took != null ? `<div class="sub">${took} с</div>` : ""}${r.error_message ? `<div class="sub" style="color:var(--bf-err,#b42318);max-width:280px">${esc(r.error_message.slice(0, 300))}</div>` : ""}</td>
					<td class="r">${r.objects || 0}<div class="sub">${__("без змін")} ${r.skipped || 0}</div></td>
					<td class="r">+${r.catalogs_created || 0} / ${r.catalogs_updated || 0}</td>
					<td class="r">+${r.documents_created || 0} / ${r.documents_updated || 0}<div class="sub">${__("розпров.")} ${r.documents_unposted || 0} · ${__("видал.")} ${r.documents_deleted || 0}</div></td>
					<td class="r">${r.issues || 0}</td><td class="r">${r.errors || 0}</td>
					<td>${r.status === "failed" && state.info.is_admin ? `<button class="os-btn" data-retry="${esc(r.name)}">${__("Повторити")}</button>` : ""}</td></tr>`;
				}).join("")}</tbody></table>`);
			$s.find("[data-retry]").on("click", (e) => frappe.xcall(OS + "retry", { name: $(e.currentTarget).data("retry") }).then(() => load()));
		});
	}

	// ---------------------------------------------------------------- settings
	// the external data processor of 1C, built from connectors/onec (connectors/onec/build)
	const EXPORTER = "/assets/beeone_app/onec/ВыгрузкаДанныхДляBeeOne.epf";

	function render_settings() {
		const info = state.info;
		// the address the browser uses: the server sees the inner port of the application (:8000) behind the proxy
		const url = window.location.origin;
		const line = `"C:\\Program Files\\1cv8\\<версія>\\bin\\1cv8.exe" ENTERPRISE /F"<каталог бази 1С>" /N"<користувач>" /P"<пароль>" /DisableStartupMessages /Execute"C:\\BeeOne\\ВыгрузкаДанныхДляBeeOne.epf" /C"changes;${url};<ключ>"`;
		$body.html(`<div class="os-grid">
			<div class="os-panel"><h4>${__("Підключення")}</h4><p>${__("Обробка 1С сама бере в BeeOne, що вже перенесено, і надсилає лише нове й змінене. Потрібні лише адреса і ключ.")}</p>
				<div class="os-row" style="margin-bottom:10px">${info.is_admin ? `
					<button class="os-btn ${info.enabled ? "" : "primary"}" data-set="enable">${info.enabled ? __("Вимкнути обмін") : __("Увімкнути обмін")}</button>
					<button class="os-btn" data-set="key">${info.has_key ? __("Замінити ключ") : __("Створити ключ")}</button>` : `<span class="os-muted">${__("Налаштування змінює адміністратор")}</span>`}</div>
				<div class="os-row" style="margin-bottom:10px"><a class="os-btn" href="${encodeURI(EXPORTER)}" download="ВыгрузкаДанныхДляBeeOne.epf">${__("Завантажити обробку 1С")}</a>
					<span class="os-muted" style="font-size:12px">${__("ВыгрузкаДанныхДляBeeOne.epf — 1С:Підприємство 8.3, звичайний застосунок")}</span></div>
				<div class="os-muted" style="font-size:12px">${__("Адреса BeeOne")}</div><div class="os-code">${esc(url)}</div>
				<div class="os-key"></div></div>
			<div class="os-panel"><h4>${__("Як запускати")}</h4>
				<ol class="os-steps"><li>${__("Вручну: у 1С «Файл» → «Відкрити» → ВыгрузкаДанныхДляBeeOne.epf. Перший раз обробка спитає адресу BeeOne і ключ, далі одразу надсилає зміни.")}</li>
				<li>${__("За розкладом: Планувальник завдань Windows → «Створити завдання» → тригер «Щодня, повторювати кожні 30 хвилин» → дія «Запуск програми» з рядком нижче (підставте шлях до обробки, базу, користувача й ключ).")}</li>
				<li>${__("Отримані пакети — на вкладці «Пакети»; помилки обміну в 1С — у журналі реєстрації (подія BeeOne.Обмін).")}</li></ol>
				<div class="os-code">${esc(line)}</div></div></div>`);
		$body.find("[data-set=enable]").on("click", () => frappe.xcall(OS + "enable", { enabled: info.enabled ? 0 : 1 }).then(() => load()));
		$body.find("[data-set=key]").on("click", () => {
			const go = () => frappe.xcall(OS + "new_key").then((key) => {
				$body.find(".os-key").html(`<div class="os-muted" style="font-size:12px">${__("Новий ключ — скопіюйте зараз, він більше не показується")}</div><div class="os-code">${esc(key)}</div>`);
				state.info.has_key = true;
			});
			info.has_key ? frappe.confirm(__("Замінити ключ? Обробка 1С зі старим ключем перестане надсилати пакети."), go) : go();
		});
	}

	// ---------------------------------------------------------------- manual packet
	const $file = $os.find(".os-file");
	$os.find(".os-upload").on("click", () => $file.val("").trigger("click"));
	$file.on("change", (e) => {
		const f = e.target.files[0];
		if (!f) return;
		const fd = new FormData();
		fd.append("file", f, f.name);
		fd.append("is_private", 1);
		frappe.dom.freeze(__("Завантаження пакета…"));
		fetch("/api/method/upload_file", { method: "POST", headers: { "X-Frappe-CSRF-Token": frappe.csrf_token, Accept: "application/json" }, body: fd })
			.then((r) => r.json())
			.then((j) => frappe.xcall(OS + "upload_packet", { file_url: j.message.file_url }))
			.then((name) => { frappe.show_alert({ message: __("Пакет {0} у черзі", [name]), indicator: "green" }); state.tab = "packets"; return load(); })
			.finally(() => frappe.dom.unfreeze());
	});

	load();
};
