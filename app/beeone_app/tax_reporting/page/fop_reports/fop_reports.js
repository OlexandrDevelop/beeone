// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

const FOP_REPORTS_METHOD = "beeone_app.tax_reporting.page.fop_reports.fop_reports.";

frappe.pages["fop-reports"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: "Звіти", single_column: true });
	const body = $(page.body);
	const call = (method, args, callback) =>
		frappe.call({ method: FOP_REPORTS_METHOD + method, args, freeze: true, callback: (r) => callback(r.message) });
	const money = (value) => format_currency(value, "UAH");
	let current = { organization: null, year: new Date().getFullYear() };
	const ROMAN = ["", "I", "II", "III", "IV"];
	const MONTHS = ["січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень", "жовтень", "листопад", "грудень"];

	// "2026/1" -> "I кв. 2026"; the year and the month are written out, a long name of a declaration is cut to one line
	function period_text(row) {
		const n = row.period_number;
		if (row.periodicity === "quarter" && ROMAN[n]) return `${ROMAN[n]} кв. ${row.year}`;
		if (row.periodicity === "half_year") return `I пів. ${row.year}`;
		if (row.periodicity === "nine_months") return `9 міс. ${row.year}`;
		if (row.periodicity === "month" && MONTHS[n - 1]) return `${MONTHS[n - 1]} ${row.year}`;
		if (row.periodicity === "year") return `${row.year} рік`;
		return row.period_label;
	}
	const short_name = (row) => (row.wizard ? "Декларація ЄП" : row.item);

	function show_list() {
		page.clear_primary_action();
		body.empty();
		call("get_reports", { organization: current.organization, year: current.year }, (data) => {
			current.organization = data.organization;
			page.set_title(`Звіти ${data.year}`);
			data.rows.forEach((row) => {
				const line = $('<div class="fop-reports-row"></div>').appendTo(body);
				const title = $('<div class="fop-reports-title"></div>').appendTo(line);
				title.attr("title", `${row.item} за ${row.period_label}`);
				$('<div class="fop-reports-name"></div>').text(`${short_name(row)} · ${period_text(row)}`).appendTo(title);
				$('<div class="fop-reports-deadline"></div>').text(`до ${frappe.datetime.str_to_user(row.deadline)}`).appendTo(title);
				$('<span class="fop-reports-state"></span>').attr("data-state", row.state).text(row.state_label).appendTo(line);
				if (row.wizard && row.state !== "early") {
					$('<button class="btn btn-default btn-sm"></button>').text("Відкрити").appendTo(line)
						.on("click", () => open_report(row));
				} else if (row.report) {
					$('<button class="btn btn-default btn-sm"></button>').text("Документ").appendTo(line)
						.on("click", () => frappe.set_route("Form", "Regulated Report", row.report));
				}
			});
			if (!data.rows.length) body.text("За цей рік звітів немає");
		});
	}

	function open_report(row) {
		const quarter = row.periodicity === "quarter" ? row.period_number : 4;
		call("open_report", { organization: current.organization, year: row.year, period: quarter }, (data) =>
			show_steps(row, data)
		);
	}

	function show_steps(row, data) {
		body.empty();
		page.set_primary_action("До списку", show_list);
		const steps = $('<div class="fop-reports-steps"></div>').appendTo(body);
		const numbers = data.numbers;
		const first = $('<div class="fop-reports-step"><h4>1. Перевірте цифри</h4></div>').appendTo(steps);
		numbers.lines.forEach((line) => {
			$('<div class="fop-reports-line"></div>')
				.append($("<span></span>").text(line.title), $("<b></b>").text(money(line.amount)))
				.appendTo(first);
			$('<div class="fop-reports-how"></div>').text(line.how).appendTo(first);
		});
		numbers.checks.forEach((c) => $("<div class='text-danger'></div>").text(`${c.code}: ${c.text}`).appendTo(first));
		$('<button class="btn btn-default btn-sm"></button>').text("Завантажити XML").appendTo(first).on("click", () =>
			window.open(`/api/method/beeone_app.tax_reporting.xml_export.download_xml?name=${encodeURIComponent(data.report)}`)
		);
		const second = $('<div class="fop-reports-step"><h4>2. Підпишіть</h4></div>').appendTo(steps);
		render_key(second, data.key, data.report, row);
		const third = $('<div class="fop-reports-step"><h4>3. Надіслати</h4></div>').appendTo(steps);
		render_send(third, data.report);
	}

	function render_key(box, key, report, row) {
		box.find(".fop-reports-key").remove();
		const area = $('<div class="fop-reports-key"></div>').appendTo(box);
		if (key.verified) {
			area.text(`Ключ перевірено: ${key.holder || ""}, діє до ${key.valid_to || ""}`);
			return;
		}
		$("<p></p>").text(key.message).appendTo(area);
		const fields = [
			{ fieldname: "key_file", fieldtype: "Attach", label: "Файл ключа (Key-6.dat, .jks, .pfx)", reqd: 1 },
			{ fieldname: "password", fieldtype: "Password", label: "Пароль до ключа", reqd: 1 },
		];
		if (key.needs_office_code) {
			fields.push({ fieldname: "office", fieldtype: "Data", label: "Код ДПС (4 цифри)", reqd: 1 });
			fields.push({ fieldname: "office_name", fieldtype: "Data", label: "Назва ДПС", reqd: 1 });
		}
		const group = new frappe.ui.FieldGroup({ fields, body: area[0] });
		group.make();
		$('<button class="btn btn-primary btn-sm"></button>').text("Зберегти і перевірити ключ").appendTo(area).on("click", () => {
			const values = group.get_values();
			if (!values) return;
			const input = area.find("input[type=file]")[0];
			const file = input && input.files[0];
			if (!file) return frappe.msgprint("Оберіть файл ключа");
			const reader = new FileReader();
			reader.onload = () => {
				const content = reader.result.split(",")[1];
				call("save_key", { organization: current.organization, file_name: file.name, content, password: values.password,
					tax_office_code: values.office, tax_office_name: values.office_name }, (r) => {
					frappe.show_alert({ message: r.message, indicator: r.ok ? "green" : "red" });
					call("get_key_status", { organization: current.organization }, (k) => render_key(box, k, report, row));
				});
			};
			reader.readAsDataURL(file);
		});
	}

	function render_send(box, report) {
		const out = $("<p></p>").appendTo(box);
		$('<button class="btn btn-primary btn-sm"></button>').text("Підписати і надіслати").appendTo(box).on("click", () =>
			call("send", { report }, (r) => out.text(r.status))
		);
		$('<button class="btn btn-default btn-sm" style="margin-left:8px"></button>').text("Оновити квитанції").appendTo(box)
			.on("click", () => call("refresh", { report }, (r) => out.text(r.reason ? `${r.status}: ${r.reason}` : r.status)));
	}

	page.set_secondary_action("Оновити", show_list);
	show_list();
};
