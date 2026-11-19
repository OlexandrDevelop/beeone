// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Panel "Норма за місяць": month norm of the saved schedule by algorithm A1 (ZAR-018).
frappe.ui.form.on("Work Schedule", {
	refresh(frm) {
		hivefirm_norm_panel(frm);
		hivefirm_holidays_button(frm);
	},
	after_save(frm) {
		hivefirm_norm_panel(frm);
	},
});

function hivefirm_norm_panel(frm) {
	if (frm.is_new()) return;
	if (!frm.norm_month) {
		const today = frappe.datetime.get_today();
		frm.norm_month = today.slice(0, 7);
	}
	const wrapper = frm.dashboard.add_section("", __("Норма за місяць"));
	frm.dashboard.wrapper.find(".hf-norm-panel").remove();
	const panel = $(`<div class="hf-norm-panel">
		<input type="month" class="form-control input-sm" style="max-width: 180px; display: inline-block" />
		<span class="hf-norm-result" style="margin-left: 12px"></span>
	</div>`).appendTo($(wrapper));
	const input = panel.find("input");
	input.val(frm.norm_month);
	const load = () => {
		if (!input.val()) return;
		frm.norm_month = input.val();
		frappe.call({
			method: "hivefirm.payroll.work_norm.get_month_norm",
			args: { schedule: frm.doc.name, month: frm.norm_month },
			callback(r) {
				const norm = r.message || {};
				panel.find(".hf-norm-result").text(
					__("Годин: {0}, днів: {1}", [norm.hours, norm.days])
				);
			},
		});
	};
	input.on("change", load);
	load();
}

// Command "Заповнити святкові дні": adds the holidays of the year to the exceptions (ZAR-019).
function hivefirm_holidays_button(frm) {
	frm.add_custom_button(__("Заповнити святкові дні"), () => {
		frappe.prompt(
			{ fieldname: "year", fieldtype: "Int", label: __("Рік"), reqd: 1, default: new Date().getFullYear() },
			(values) => {
				frm.call("fill_holidays", { year: values.year }).then(() => frm.dirty());
			},
			__("Заповнити святкові дні")
		);
	});
}
