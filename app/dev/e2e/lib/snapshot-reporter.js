// Reporter of the run snapshot: the HiveFirm and beeone commits the run went on and the defects it touched.
// Writes OUT/snapshot.json and prints a short summary; the BUG ids come from test.fail(true, "BUG <id>") annotations.
const fs = require("fs");
const path = require("path");
const { SNAPSHOT } = require("./env");

class SnapshotReporter {
	constructor({ outputFile }) {
		this.file = outputFile;
		this.bugs = [];
		this.tests = 0;
		this.started = new Date().toISOString();
	}

	onTestEnd(test, result) {
		this.tests++;
		// test.fail() called in the test body is a runtime annotation (result.annotations), a static one is on the test
		const seen = new Set();
		for (const a of [...test.annotations, ...(result.annotations || [])]) {
			if (seen.has(a.description)) continue;
			seen.add(a.description);
			const m = a.type === "fail" && /^BUG\s+(\S+)/.exec(a.description || "");
			if (!m) continue;
			// a test marked as failing that passed: the defect is probably fixed (status: fixed, remove test.fail)
			const outcome = result.status === "passed" ? "не відтворено — тест пройшов" : result.status === "failed" ? "відтворено" : result.status;
			this.bugs.push({ id: m[1], test: test.title, file: path.basename(test.location.file), outcome });
		}
	}

	onEnd(result) {
		const snapshot = { ...SNAPSHOT, started: this.started, finished: new Date().toISOString(), status: result.status, tests: this.tests, bugs: this.bugs };
		fs.mkdirSync(path.dirname(this.file), { recursive: true });
		fs.writeFileSync(this.file, JSON.stringify(snapshot, null, 1));
		console.log(`\nЗнімок: HiveFirm ${SNAPSHOT.beeone_app}, beeone ${SNAPSHOT.beeone}, сайт ${SNAPSHOT.site}`);
		for (const b of this.bugs) console.log(`  BUG ${b.id} (${b.test.split(" ")[0]}): ${b.outcome}`);
	}

	printsToStdio() {
		return false;
	}
}

module.exports = SnapshotReporter;
