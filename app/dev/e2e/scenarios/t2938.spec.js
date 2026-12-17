// T-2938: «Склади», «Магазини», «Підрозділи» — три пункти меню на один довідник «Структурна одиниця»; «Комірки».
const { test, expect } = require("../lib/fixtures");

const KINDS = [
	{ section: "supply_chain", label: "Склади", unit_type: "warehouse", title: "Новий склад" },
	{ section: "sales", label: "Магазини", unit_type: "retail_store", title: "Новий магазин" },
	{ section: "settings", label: "Підрозділи", unit_type: "department", title: "Новий підрозділ" },
];

for (const kind of KINDS) {
	test(`T-2938 «${kind.label}»: список зі своєю назвою й відбором, нова форма з типом «${kind.unit_type}»`, async ({ page, desk, admin }, info) => {
		const settings = await admin.get_doc("BeeOne Settings", "BeeOne Settings");
		if (kind.unit_type === "retail_store" && !settings.use_retail) await admin.update("BeeOne Settings", "BeeOne Settings", { use_retail: 1 });
		await desk.open();
		const win = await desk.menu(kind.section, kind.label);
		await expect(win.locator(".bo-win-title")).toHaveText(kind.label);
		await page.waitForFunction(() => window.cur_list && window.cur_list.filter_area.exists(["Business Unit", "unit_type", "=", window.cur_list.get_filter_value("unit_type")]));
		expect(await page.evaluate(() => cur_list.get_filter_value("unit_type"))).toBe(kind.unit_type);
		await info.attach(`${kind.label} (список)`, { body: await page.screenshot(), contentType: "image/png" });
		await page.evaluate(() => cur_list.make_new_doc());
		await expect(page.locator(`.bo-win.is-active[data-key^="Form/Business Unit/new-"], [data-key^="Form/Business Unit/new-"]`).first()).toBeVisible();
		await desk.form_ready();
		await expect.poll(() => page.evaluate(() => cur_frm.page.$title_area.find(".title-text").text().trim())).toBe(kind.title);
		await expect(page.locator(".bo-win-title", { hasText: kind.title }).first()).toBeVisible();
		expect(await page.evaluate(() => cur_frm.doc.unit_type)).toBe(kind.unit_type);
		await info.attach(`${kind.label} (форма)`, { body: await page.screenshot(), contentType: "image/png" });
	});
}
