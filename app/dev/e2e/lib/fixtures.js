// Fixtures of every scenario: `test` and `expect` of @playwright/test with
//   api   — REST client logged in as the test user (test data through /api/resource, /api/method);
//   admin — the same as Administrator (only for checks the test user may not do);
//   desk  — helpers of the shell: menu, windows, forms, table parts, posting, reports (lib/desk.js);
//   page  — the browser page, already logged in as the test user, with an empty window layout;
//   js_errors — JS errors and console errors of the page (UI-014): a scenario fails on any of them.
// A scenario that must start logged out: test.use({ logged_in: false }).
// A scenario that expects a console error of its own: test.use({ ignore_console: [/regex/] }).
const base = require("@playwright/test");
const { Api, make_tag } = require("./api");
const { Desk } = require("./desk");
const { ENV } = require("./env");

// noise that is not a defect of the page: aborted requests, sockets, the dev tools hint
const IGNORE_CONSOLE = [/Failed to load resource/, /favicon/i, /socket\.io/i, /WebSocket/i, /ResizeObserver loop/i, /Download the Vue Devtools/i];

const test = base.test.extend({
	logged_in: [true, { option: true }],
	ignore_console: [[], { option: true }],

	tag: async ({}, use) => use(make_tag()),

	api: async ({}, use) => use(await new Api(ENV.url).login(ENV.user, ENV.password)),

	admin: async ({}, use) => use(await new Api(ENV.url).login("Administrator", ENV.admin_password)),

	js_errors: [
		async ({ page, ignore_console }, use, info) => {
			const errors = [];
			const skip = [...IGNORE_CONSOLE, ...ignore_console];
			page.on("pageerror", (e) => errors.push(`JS: ${e.message.split("\n")[0]}`));
			page.on("console", (m) => {
				if (m.type() !== "error") return;
				const text = m.text();
				if (skip.some((r) => r.test(text))) return;
				// a server traceback printed by the desk: its last line names the exception
				const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
				errors.push(`console: ${(lines[0].startsWith("Traceback") ? "server: " + lines[lines.length - 1] : lines[0]).slice(0, 300)}`);
			});
			await use(errors);
			if (errors.length) await info.attach("js-errors.txt", { body: errors.join("\n"), contentType: "text/plain" });
			// UI-014: no scenario may give JS errors in the browser console
			base.expect(errors, "JS errors in the browser console (UI-014)").toEqual([]);
		},
		{ auto: true },
	],

	page: async ({ page, logged_in, api }, use, info) => {
		// every scenario starts from an empty desk: the window layout of the user is stored on the server
		await api.call("frappe.beeone.shell.reset_layout");
		if (logged_in) {
			const res = await page.request.post("/api/method/login", { form: { usr: ENV.user, pwd: ENV.password } });
			base.expect(res.ok(), `login of ${ENV.user}`).toBeTruthy();
		}
		await use(page);
		// a test marked test.fail(true, "BUG <id>") fails as expected, and Playwright keeps no screenshot of it:
		// the evidence for the defect file is saved here (OUT/results/<test>/bug-screenshot.png)
		if (info.annotations.some((a) => a.type === "fail" && /^BUG /.test(a.description || "")) && !page.isClosed()) {
			const shot = info.outputPath("bug-screenshot.png");
			if (await page.screenshot({ path: shot }).then(() => true, () => false)) await info.attach("bug-screenshot", { path: shot, contentType: "image/png" });
		}
	},

	desk: async ({ page, api }, use) => use(new Desk(page, api)),
});

module.exports = { test, expect: base.expect, ENV };
