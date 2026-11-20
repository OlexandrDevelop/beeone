// Зведена таблиця реєстру дефектів e2e: docs/тестування/дефекти/<ID-сценарію>-<n>.md (один файл — один дефект).
// Індекс генерується з файлів, у репозиторій не комітиться.
//   node dev/e2e/defects.cjs [<корінь репозиторію>] [--check]   (або dev/e2e/run.sh defects [--check])
// Перевіряє frontmatter кожного файлу і відповідність позначкам test.fail(true, "BUG <id>") у dev/e2e/scenarios;
// з --check завершується з кодом 1, якщо є помилки.
const fs = require("fs");
const path = require("path");

const args = process.argv.slice(2);
const CHECK = args.includes("--check");
const ROOT = path.resolve(args.find((a) => !a.startsWith("--")) || path.join(__dirname, "../.."));
const DIR = path.join(ROOT, "docs/тестування/дефекти");
const SPEC = path.join(ROOT, "docs/тестування/сценарії-e2e.md");
const SCENARIOS = path.join(ROOT, "dev/e2e/scenarios");

const FIELDS = ["id", "scenario", "title", "status", "found", "found_in", "beeone", "fixed_in", "doc", "task"];
const STATUSES = { open: "відкритий", fixed: "виправлений", wontfix: "не виправлятиметься" };
const SHA = /^[0-9a-f]{7,40}$/;

// frontmatter між рядками «---»: key: value (значення може бути в лапках)
function frontmatter(text) {
	const m = /^---\r?\n([\s\S]*?)\r?\n---/.exec(text);
	if (!m) return null;
	const out = {};
	for (const line of m[1].split(/\r?\n/)) {
		const kv = /^([A-Za-z_]+):\s*(.*)$/.exec(line);
		if (kv) out[kv[1]] = kv[2].trim().replace(/^(["'])(.*)\1$/, "$2");
	}
	return out;
}

// розділи переліку сценаріїв: ID → «0. Оболонка й загальне»
function sections() {
	const map = new Map();
	const order = [];
	let current = "";
	for (const line of fs.readFileSync(SPEC, "utf8").split("\n")) {
		const h = /^##\s+(.+)$/.exec(line);
		if (h) {
			current = h[1].trim();
			order.push(current);
			continue;
		}
		const row = /^\|\s*([A-Z0-9]+-\d+)\s*\|/.exec(line);
		if (row) map.set(row[1], current);
	}
	return { map, order };
}

// BUG-id з позначок test.fail(true, "BUG <id>") у файлах сценаріїв
function markers() {
	const out = new Map();
	if (!fs.existsSync(SCENARIOS)) return out;
	for (const f of fs.readdirSync(SCENARIOS).filter((f) => /\.spec\.[cm]?[jt]s$/.test(f))) {
		const text = fs.readFileSync(path.join(SCENARIOS, f), "utf8");
		for (const m of text.matchAll(/test\.fail\(\s*true\s*,\s*["'`]BUG\s+([^"'`\s]+)["'`]/g)) out.set(m[1], f);
	}
	return out;
}

const errors = [];
const warnings = [];
const { map: scenario_section, order } = sections();
const marked = markers();
const defects = [];

const files = fs.existsSync(DIR) ? fs.readdirSync(DIR).filter((f) => f.endsWith(".md") && !f.startsWith("_")).sort() : [];
for (const f of files) {
	const fm = frontmatter(fs.readFileSync(path.join(DIR, f), "utf8"));
	const where = `дефекти/${f}`;
	if (!fm) {
		errors.push(`${where}: немає frontmatter`);
		continue;
	}
	for (const k of FIELDS) if (!(k in fm)) errors.push(`${where}: немає поля ${k}`);
	if (fm.id !== f.replace(/\.md$/, "")) errors.push(`${where}: id «${fm.id}» не збігається з назвою файлу`);
	if (!scenario_section.has(fm.scenario)) errors.push(`${where}: сценарію ${fm.scenario} немає в docs/тестування/сценарії-e2e.md`);
	else if (!new RegExp(`^${fm.scenario}-\\d+$`).test(fm.id || "")) errors.push(`${where}: id має бути ${fm.scenario}-<n>`);
	if (!(fm.status in STATUSES)) errors.push(`${where}: status «${fm.status}» — лише ${Object.keys(STATUSES).join(" | ")}`);
	if (!/^\d{4}-\d{2}-\d{2}$/.test(fm.found || "")) errors.push(`${where}: found — дата ISO (РРРР-ММ-ДД)`);
	if (!SHA.test(fm.found_in || "")) errors.push(`${where}: found_in — SHA коміту HiveFirm`);
	if (!SHA.test(fm.beeone || "")) errors.push(`${where}: beeone — SHA beeone на стеку`);
	if (fm.status === "fixed" && !SHA.test(fm.fixed_in || "")) errors.push(`${where}: виправлений дефект потребує fixed_in (SHA)`);
	if (fm.status === "open" && fm.fixed_in) errors.push(`${where}: відкритий дефект має порожній fixed_in`);
	if (!/^docs\/.+:\d+/.test(fm.doc || "")) errors.push(`${where}: doc — docs/…:рядок специфікації`);
	if (fm.status === "open" && !marked.has(fm.id)) warnings.push(`${where}: відкритий, але в сценаріях немає test.fail(true, "BUG ${fm.id}")`);
	if (fm.status !== "open" && marked.has(fm.id)) errors.push(`${where}: статус ${fm.status}, а ${marked.get(fm.id)} ще позначає test.fail("BUG ${fm.id}") — приберіть позначку`);
	defects.push({ ...fm, section: scenario_section.get(fm.scenario) || "?" });
}
for (const [id, f] of marked) if (!files.includes(`${id}.md`)) errors.push(`${f}: test.fail("BUG ${id}") без файлу docs/тестування/дефекти/${id}.md`);

// зведена таблиця за розділами
const lines = ["# Реєстр дефектів e2e (згенеровано з docs/тестування/дефекти)", "", "| Розділ | Відкриті | Виправлені | Не виправлятимуться |", "|---|---|---|---|"];
const total = { open: 0, fixed: 0, wontfix: 0 };
for (const s of [...order, "?"]) {
	const of = defects.filter((d) => d.section === s);
	if (!of.length) continue;
	const n = (st) => of.filter((d) => d.status === st).length;
	for (const st of Object.keys(total)) total[st] += n(st);
	lines.push(`| ${s} | ${n("open")} | ${n("fixed")} | ${n("wontfix")} |`);
}
lines.push(`| **Разом** | **${total.open}** | **${total.fixed}** | **${total.wontfix}** |`, "");
for (const [st, label] of Object.entries(STATUSES)) {
	const of = defects.filter((d) => d.status === st);
	if (!of.length) continue;
	lines.push(`## ${label[0].toUpperCase() + label.slice(1)} (${of.length})`, "", "| ID | Сценарій | Що не так | Знайдено | Виправлено | Задача |", "|---|---|---|---|---|---|");
	for (const d of of) lines.push(`| ${d.id} | ${d.scenario} | ${d.title} | ${d.found} · ${String(d.found_in).slice(0, 8)} / beeone ${String(d.beeone).slice(0, 8)} | ${d.fixed_in ? String(d.fixed_in).slice(0, 8) : ""} | ${d.task || ""} |`);
	lines.push("");
}
if (warnings.length) lines.push("Попередження:", ...warnings.map((w) => `- ${w}`), "");
if (errors.length) lines.push("Помилки:", ...errors.map((e) => `- ${e}`), "");
console.log(lines.join("\n"));
process.exit(CHECK && errors.length ? 1 : 0);
