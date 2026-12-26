// DEMO-01 (T-2780): the demo site — open the site without login → the desktop with the banner → create and post a
// document → the trial balance (ОСВ). Runs only against a demo site (site_config beeone_demo_mode), otherwise skipped:
//   E2E_URL=http://<demo site> E2E_USER=- E2E_PASSWORD=- dev/e2e/run.sh test DEMO-01
const { test, expect } = require("@playwright/test");
const { Desk } = require("../lib/desk");
const S = require("../lib/sales");

test("DEMO-01 демо-сайт: вхід без логіну, банер, документ проведено, ОСВ", async ({ page }) => {
	const desk = new Desk(page);
	await test.step("відкрити сайт: без форми входу — робочий стіл під користувачем «Демо»", async () => {
		await page.goto("/");
		await page.waitForLoadState("domcontentloaded");
		test.skip(/\/login/.test(page.url()), "not a demo site (beeone_demo_mode is off): the login form is shown");
		await expect(page).toHaveURL(/\/desk/);
		await desk.shell_ready();
		const boot = await page.evaluate(() => ({ user: frappe.session.user, demo: frappe.boot.beeone_demo, first_run: frappe.boot.beeone_first_run }));
		expect(boot.user).not.toBe("Guest");
		expect(boot.user).not.toBe("Administrator");
		expect(boot.demo).toBeTruthy();
		expect(boot.first_run && boot.first_run.show).toBeFalsy();
		await expect(page.locator("#login_email")).toHaveCount(0);
	});

	await test.step("банер «Демо-версія»: дані скидаються щоночі, кнопка на beeone.tech", async () => {
		const banner = page.locator("#bo-demo");
		await expect(banner).toBeVisible();
		await expect(banner).toContainText("Демо-версія");
		await expect(banner).toContainText("Дані скидаються щоночі");
		const cta = banner.locator("a.bo-demo-cta");
		await expect(cta).toHaveText("Спробувати у своїй хмарі");
		await expect(cta).toHaveAttribute("href", "https://beeone.tech/");
		await expect(page.locator("#bo-rail .bo-rail-ai")).toBeVisible();
	});

	const today = await page.evaluate(() => frappe.datetime.get_today());
	let org;
	await test.step("створити й провести документ: копія демо-надходження на рахунок з датою сьогодні, кнопка «Провести»", async () => {
		const source = await page.evaluate(() => frappe.xcall("frappe.client.get_list", { doctype: "Bank Receipt", filters: { docstatus: 1 }, fields: ["name", "organization"], limit_page_length: 1, order_by: "creation asc" }));
		expect(source.length).toBe(1);
		org = source[0].organization;
		await desk.open_form("Bank Receipt", source[0].name);
		await page.evaluate(() => {
			const copy = frappe.model.copy_doc(cur_frm.doc);
			frappe.set_route("Form", copy.doctype, copy.name);
		});
		await expect(page.locator(`.bo-win.is-active[data-key^="Form/Bank Receipt/new-"]`)).toBeVisible();
		await desk.form_ready();
		await page.evaluate((d) => cur_frm.set_value("posting_date", d), today);
		// питання форми після зміни дати — «Так», потім «Записати»
		const yes = page.locator(".modal.show").getByRole("button", { name: "Так", exact: true }).filter({ visible: true }).last();
		const answer = async () => {
			if (await yes.isVisible().catch(() => false)) await yes.click().catch(() => {});
		};
		await page.waitForTimeout(1000);
		await answer();
		await page.waitForTimeout(1000);
		await answer();
		await desk.idle();
		await page.evaluate(() => cur_frm.save());
		await expect
			.poll(async () => {
				await answer();
				return page.evaluate(() => !cur_frm.is_new() && !cur_frm.is_dirty());
			}, { timeout: 30000 })
			.toBeTruthy();
		await desk.idle();
		expect(await desk.value("document_amount")).toBeGreaterThan(0);
		await desk.post();
		const doc = await desk.doc();
		expect(doc.docstatus).toBe(1);
		expect(doc.owner).not.toBe("Administrator");
	});

	await test.step("ОСВ за поточний місяць: є рядки, Σ оборотів Дт = Σ оборотів Кт", async () => {
		const rows = await S.report(desk, "Ledger Trial Balance", { date_from: today.slice(0, 8) + "01", date_to: today, organizations: [org] });
		const top = rows.filter((r) => r && r.account_code && !r.indent);
		expect(top.length).toBeGreaterThan(5);
		const sum = (f) => Math.round(top.reduce((s, r) => s + (Number(r[f]) || 0), 0) * 100);
		expect(sum("turnover_dr")).toBeGreaterThan(0);
		expect(sum("turnover_dr")).toBe(sum("turnover_cr"));
		await page.screenshot({ path: `${process.env.OUT || "/tmp/hf-e2e"}/demo-01-trial-balance.png` });
	});

	await test.step("сервер відхиляє зміну пароля й AI", async () => {
		const refused = await page.evaluate(async () => {
			const out = {};
			for (const m of ["frappe.core.doctype.user.user.update_password", "frappe.beeone.ai.api.bootstrap"]) {
				const r = await fetch(`/api/method/${m}`, { method: "POST", headers: { "X-Frappe-CSRF-Token": frappe.csrf_token, "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ new_password: "x-Very-Long-Password-1", old_password: "y" }) });
				out[m] = { status: r.status, text: (await r.text()).slice(0, 400) };
			}
			return out;
		});
		for (const r of Object.values(refused)) {
			expect(r.status).toBe(403);
			expect(r.text).toContain("демо-версії");
		}
	});
});
