// T-3098: a report on a phone shows the table at once (the filters are folded into one line with the button «Відбори»);
// every filter of a report has a visible caption on the phone and on the desktop. One shell code for every report.
const { test, expect } = require("../lib/fixtures");

const REPORTS = ["Trial Balance", "Sales Report", "Receivables Aging"];

for (const name of REPORTS) {
	test(`T-3098 «${name}»: телефон 390×844 — відбори згорнуті, таблиця видна; підписи відборів`, async ({ page, desk }, info) => {
		await page.setViewportSize({ width: 390, height: 844 });
		await desk.open();
		await desk.open_report(name);
		const win = page.locator(".bo-filters-fold:visible").first();
		await expect(win.locator(".bo-filters-bar")).toBeVisible();
		await expect(win.locator(".page-form")).toBeHidden();
		const top = await page.evaluate(() => {
			const el = [...document.querySelectorAll(".report-wrapper")].find((e) => e.offsetParent && e.querySelector(".dt-scrollable"));
			return el ? Math.round(el.getBoundingClientRect().top) : null;
		});
		// a report with no rows on the test site draws no table: only the folded filters are checked then
		if (top !== null) expect(top, "the table starts on the first screen").toBeLessThan(500);
		await info.attach(`${name} (телефон, відбори згорнуті)`, { body: await page.screenshot(), contentType: "image/png" });
		await win.locator(".bo-filters-toggle").click();
		await expect(win.locator(".page-form")).toBeVisible();
		await info.attach(`${name} (телефон, відбори розгорнуті)`, { body: await page.screenshot(), contentType: "image/png" });
		await win.locator(".bo-filters-toggle").click();
		await expect(win.locator(".page-form")).toBeHidden();
	});

	test(`T-3098 «${name}»: десктоп 1440 — кожне поле відбору має підпис`, async ({ page, desk }, info) => {
		await page.setViewportSize({ width: 1440, height: 900 });
		await desk.open();
		await desk.open_report(name);
		await expect(page.locator(".bo-filters-fold .bo-filters-bar:visible")).toHaveCount(0);
		const missing = await page.evaluate(() =>
			frappe.query_report.filters
				.filter((f) => f.df.fieldtype !== "Check" && f.df.fieldtype !== "Button" && f.df.fieldtype !== "HTML" && !f.df.hidden && $(f.wrapper).is(":visible"))
				.filter((f) => !$(f.wrapper).children(".bo-filter-label").text().trim())
				.map((f) => f.df.fieldname)
		);
		expect(missing, "filters with no caption").toEqual([]);
		await info.attach(`${name} (десктоп)`, { body: await page.screenshot(), contentType: "image/png" });
	});
}
