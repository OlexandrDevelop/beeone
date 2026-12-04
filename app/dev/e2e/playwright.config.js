// @playwright/test configuration of the HiveFirm e2e scenarios; run through dev/e2e/run.sh test.
// One worker: the scenarios share the test user, and the window layout of a user is stored on the server.
const { defineConfig } = require("@playwright/test");
const { ENV, SNAPSHOT } = require("./lib/env");

const OUT = process.env.OUT || "/tmp/hf-e2e";

module.exports = defineConfig({
	testDir: "./scenarios",
	outputDir: `${OUT}/results`,
	workers: 1,
	fullyParallel: false,
	retries: 0,
	timeout: 180000,
	expect: { timeout: 15000, toHaveScreenshot: { maxDiffPixelRatio: 0.02, animations: "disabled", caret: "hide" } },
	// еталонні скриншоти NF-01 — dev/e2e/baselines; оновлюються командою run.sh update-baselines
	snapshotPathTemplate: "{testDir}/../baselines/{arg}{ext}",
	reporter: [["list"], ["html", { outputFolder: `${OUT}/report`, open: "never" }], ["junit", { outputFile: `${OUT}/junit.xml` }], ["json", { outputFile: `${OUT}/results.json` }], ["./lib/snapshot-reporter.js", { outputFile: `${OUT}/snapshot.json` }]],
	// знімок прогону: коміти HiveFirm і beeone (у заголовку HTML-звіту)
	metadata: { HiveFirm: SNAPSHOT.beeone_app, beeone: SNAPSHOT.beeone, "Сайт": SNAPSHOT.site },
	use: {
		baseURL: ENV.url,
		viewport: { width: 1600, height: 960 },
		locale: "uk-UA",
		timezoneId: "Europe/Kyiv",
		actionTimeout: 20000,
		navigationTimeout: 60000,
		screenshot: "only-on-failure",
		trace: "retain-on-failure",
	},
});
