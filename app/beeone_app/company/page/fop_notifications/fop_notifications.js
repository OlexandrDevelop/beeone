// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// «Сповіщення» режиму ФОП: пошта (лише інформація) і Telegram (бот BeeOne або власний бот сайту).
const FN = "beeone_app.company.fop_telegram.";

frappe.pages["fop-notifications"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Сповіщення"), single_column: true });
	const body = $('<div class="fop-notifications"></div>').appendTo($(page.body));

	function card(title) {
		const box = $('<div class="fop-notifications-card"></div>').appendTo(body);
		$("<h5>").text(title).appendTo(box);
		return box;
	}

	function act(method, args, done) {
		return frappe.call({ method: FN + method, args: args || {}, freeze: true }).then((r) => done && done(r.message));
	}

	function show_link(box, res) {
		const out = $('<div class="fop-notifications-link"></div>').appendTo(box);
		$("<img class='fop-notifications-qr'>").attr("src", res.qr).attr("alt", "QR").appendTo(out);
		$("<a target='_blank' rel='noopener'>").attr("href", res.url).text(res.url).appendTo(out);
		$("<p class='text-muted'>")
			.text(__("Відкрийте посилання або відскануйте код у Telegram і натисніть «Почати». Код діє 15 хвилин."))
			.appendTo(out);
	}

	function render_telegram(s) {
		const box = card(__("Telegram"));
		if (!s.channel) {
			$("<p class='text-muted'>")
				.text(
					s.cloud
						? __("Бот Telegram доступний у підписці BeeOne з функцією Telegram.")
						: __("Підключіть бота BeeOne (потрібна підписка BeeOne) або вкажіть власного бота нижче.")
				)
				.appendTo(box);
			return;
		}
		const via = s.channel === "own" ? __("власний бот") + (s.bot_username ? " @" + s.bot_username : "") : __("бот BeeOne");
		const status = s.error ? s.error : s.linked ? __("Підключено") : __("Не підключено");
		$("<p>").text(__("Стан: {0} ({1})", [status, via])).appendTo(box);
		const buttons = $('<div class="fop-notifications-buttons"></div>').appendTo(box);
		const btn = (label, handler, cls) =>
			$("<button class='btn btn-sm'>").addClass(cls || "btn-default").text(label).on("click", handler).appendTo(buttons);
		btn(s.linked ? __("Підключити знову") : __("Підключити"), () => act("link", {}, (res) => show_link(box, res)), "btn-primary");
		if (s.linked) {
			btn(__("Надіслати тестове"), () => act("send_test", {}, () => frappe.show_alert({ message: __("Надіслано"), indicator: "green" })));
			btn(__("Відключити"), () => act("unlink", {}, load));
		}
	}

	function render_own_bot(s) {
		const box = card(__("Власний бот"));
		$("<p class='text-muted'>")
			.text(__("Для сайту, що працює на вашому сервері: створіть бота в @BotFather і вставте його токен."))
			.appendTo(box);
		const input = $("<input type='password' class='form-control' autocomplete='off'>").appendTo(box);
		input.attr("placeholder", s.own_bot ? __("Новий токен (поточний збережено)") : __("Токен бота"));
		const buttons = $('<div class="fop-notifications-buttons"></div>').appendTo(box);
		$("<button class='btn btn-sm btn-primary'>")
			.text(__("Зберегти бота"))
			.on("click", () => {
				const token = input.val();
				input.val("");
				act("set_own_bot", { token }, load);
			})
			.appendTo(buttons);
		if (s.own_bot) {
			$("<button class='btn btn-sm btn-default'>").text(__("Прибрати бота")).on("click", () => act("remove_own_bot", {}, load)).appendTo(buttons);
		}
	}

	function load() {
		frappe.call({ method: FN + "state" }).then((r) => {
			const s = r.message || {};
			body.empty();
			const mail = card(__("Пошта"));
			$("<p>")
				.text(__("Сповіщення надходять на пошту {0}. Налаштувати її тут не можна.", [s.email || "—"]))
				.appendTo(mail);
			render_telegram(s);
			if (s.can_manage_bot) render_own_bot(s);
		});
	}

	wrapper.fop_notifications = { load };
	load();
};

frappe.pages["fop-notifications"].on_page_show = function (wrapper) {
	wrapper.fop_notifications && wrapper.fop_notifications.load();
};
