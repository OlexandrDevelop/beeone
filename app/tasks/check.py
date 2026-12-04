#!/usr/bin/env python3
"""Check the HiveFirm task files and compute the waves.

Usage: python3 tasks/check.py [--only PREFIX[,PREFIX]] [--no-waves]

Checks: front matter, unique IDs, existing doc files, resolvable depends/needs,
no cycles, one `structure` task per doc file, every doc file covered.
Writes tasks/хвилі.md unless --only or --no-waves is given.
"""

import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "tasks"
DOCS = ROOT / "docs"

KINDS = {
	"structure", "data", "behavior", "checks", "posting", "basis", "status", "print",
	"list", "report", "processing", "integration", "platform",
}
REQUIRED = ["id", "title", "kind", "docs", "depends", "files", "tests"]
LIST_KEYS = {"docs", "depends", "needs", "files", "tests"}
ID_RE = re.compile(r"^[A-Z]{3}-\d{3}$")
SKIP = {"README.md", "ПРАВИЛА.md", "хвилі.md"}
# docs/ folders that are not requirements: audit reports, lists of browser test scenarios
NOT_REQUIREMENTS = {"audits", "тестування"}

PREFIX_DIR = {
	"FND": "фундамент", "KOM": "компанія", "KNT": "контрагенти", "NOM": "номенклатура",
	"CIN": "ціноутворення", "CRM": "crm", "PRD": "продажі", "ZAK": "закупівлі", "SKL": "склад",
	"VYR": "виробництво", "ROB": "роботи-і-послуги", "ROZ": "роздріб", "GRO": "гроші",
	"VZR": "взаєморозрахунки", "ZAR": "зарплата", "MAI": "майно", "FIN": "фінанси",
	"BUD": "бюджетування", "PDV": "пдв", "BUH": "бухоблік", "ZVT": "звітність",
	"ADM": "адміністрування",
}


def parse(path):
	text = path.read_text(encoding="utf-8")
	m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
	if not m:
		return None, text
	meta = {}
	for line in m.group(1).splitlines():
		if not line.strip():
			continue
		key, _, value = line.partition(":")
		key, value = key.strip(), value.strip()
		if key in LIST_KEYS:
			meta[key] = [v.strip() for v in value.split(",") if v.strip() and v.strip() != "—"]
		else:
			meta[key] = value
	return meta, m.group(2)


def main(argv):
	only = None
	if "--only" in argv:
		only = set(argv[argv.index("--only") + 1].split(","))
	write_waves = only is None and "--no-waves" not in argv

	errors, warnings = [], []
	tasks = {}
	for path in sorted(TASKS.rglob("*.md")):
		if path.name in SKIP:
			continue
		meta, body = parse(path)
		rel = path.relative_to(ROOT)
		if meta is None:
			errors.append(f"{rel}: no front matter")
			continue
		tid = meta.get("id", "")
		prefix = tid[:3]
		if only and prefix not in only:
			tasks[tid] = (meta, body, rel, False)
			continue
		for key in REQUIRED:
			if key not in meta:
				errors.append(f"{rel}: missing `{key}`")
		if not ID_RE.match(tid):
			errors.append(f"{rel}: bad id {tid!r}")
		if not path.name.startswith(tid + "-"):
			errors.append(f"{rel}: file name must start with `{tid}-`")
		if PREFIX_DIR.get(prefix) != path.parent.name:
			errors.append(f"{rel}: prefix {prefix} belongs to tasks/{PREFIX_DIR.get(prefix)}/")
		if tid in tasks:
			errors.append(f"{rel}: duplicate id {tid} (also {tasks[tid][2]})")
		if meta.get("kind") not in KINDS:
			errors.append(f"{rel}: bad kind {meta.get('kind')!r}")
		for doc in meta.get("docs", []):
			if not (DOCS / doc.split("#")[0]).is_file():
				errors.append(f"{rel}: doc file not found: {doc}")
		if len(meta.get("tests", [])) != 1:
			errors.append(f"{rel}: `tests` must name exactly one test file")
		tests = re.findall(r"^- \[[ xX]\] ", body.split("## Тести", 1)[-1].split("\n## ", 1)[0], re.M)
		if "## Тести" not in body or not tests:
			errors.append(f"{rel}: no tests in «## Тести»")
		elif len(tests) > 35:
			warnings.append(f"{rel}: {len(tests)} tests (split the task?)")
		for section in ("## Мета", "## Що зробити", "## Критерії готовності"):
			if section not in body:
				errors.append(f"{rel}: missing «{section}»")
		done_tests = re.findall(r"^- \[[xX]\] ", body.split("## Тести", 1)[-1].split("\n## ", 1)[0], re.M)
		is_done = bool(tests) and len(done_tests) == len(tests)
		tasks[tid] = (meta, body, rel, is_done)

	def mine(tid):
		return only is None or tid[:3] in only

	# structure task per doc file, and doc+kind index
	structure = defaultdict(list)
	by_doc_kind = defaultdict(list)
	covered = set()
	for tid, (meta, _, _, _) in tasks.items():
		for doc in meta.get("docs", []):
			file = doc.split("#")[0]
			covered.add(file)
			by_doc_kind[(file, meta.get("kind"))].append(tid)
		if meta.get("kind") == "structure" and meta.get("docs"):
			structure[meta["docs"][0].split("#")[0]].append(tid)
	for file, ids in structure.items():
		if len(ids) > 1 and any(mine(i) for i in ids):
			errors.append(f"{file}: several structure tasks {ids}")

	# coverage
	for d in sorted(p for p in DOCS.iterdir() if p.is_dir()):
		if d.name in NOT_REQUIREMENTS:
			continue
		prefixes = [p for p, name in PREFIX_DIR.items() if name == d.name]
		if only and not set(prefixes) & only:
			continue
		for f in sorted(d.glob("*.md")):
			file = f"{d.name}/{f.name}"
			if f.name == "README.md":
				continue
			if file not in covered:
				errors.append(f"docs/{file}: not covered by any task")
			elif file not in structure:
				errors.append(f"docs/{file}: no structure task")

	# resolve dependencies
	graph = {}
	for tid, (meta, _, rel, _) in tasks.items():
		deps = set()
		for dep in meta.get("depends", []):
			if dep not in tasks:
				(errors if mine(tid) else warnings).append(f"{rel}: unknown depends {dep}")
			else:
				deps.add(dep)
		for need in meta.get("needs", []):
			file, _, kind = need.partition("#")
			if not (DOCS / file).is_file():
				(errors if mine(tid) else warnings).append(f"{rel}: needs unknown doc {need}")
				continue
			found = by_doc_kind.get((file, kind)) if kind else structure.get(file)
			if not found:
				msg = f"{rel}: needs {need}: no task for it yet"
				(warnings if only else errors).append(msg)
				continue
			deps.update(t for t in found if t != tid)
		graph[tid] = deps

	# cycles and waves
	level, state = {}, {}

	def visit(tid, stack):
		if state.get(tid) == 1:
			errors.append("cycle: " + " → ".join(stack[stack.index(tid):] + [tid]))
			return 0
		if state.get(tid) == 2:
			return level[tid]
		state[tid] = 1
		lv = 1 + max((visit(d, stack + [tid]) for d in graph.get(tid, ())), default=0)
		state[tid] = 2
		level[tid] = lv
		return lv

	for tid in sorted(graph):
		visit(tid, [])

	for w in warnings:
		print("warning:", w)
	for e in errors:
		print("ERROR:", e)
	shown = [t for t in tasks if mine(t)]
	done_count = sum(1 for _, _, _, done in tasks.values() if done)
	print(f"{len(shown)} tasks checked ({done_count} done), {len(errors)} errors, {len(warnings)} warnings")

	if write_waves and not errors:
		waves = defaultdict(list)
		for tid, lv in level.items():
			waves[lv].append(tid)
		lines = [
			"# Хвилі задач",
			"",
			"Згенеровано `python3 tasks/check.py`, вручну не редагувати. Хвиля задачі = 1 + найбільша хвиля її залежностей; "
			"задачі однієї хвилі можна виконувати паралельно (з урахуванням спільних файлів).",
			"",
			f"Усього задач: {len(tasks)}; виконано: {done_count}; хвиль: {len(waves)}.",
			"",
		]
		for lv in sorted(waves):
			lines += [f"## Хвиля {lv} ({len(waves[lv])})", "", "| ID | Задача | Вид | Залежить від | Стан |", "|---|---|---|---|---|"]
			for tid in sorted(waves[lv]):
				meta, _, rel, is_done = tasks[tid]
				deps = ", ".join(sorted(graph[tid])) or "—"
				status = "✅ Готово" if is_done else "⬜"
				lines.append(f"| [{tid}]({rel.relative_to('tasks')}) | {meta['title']} | {meta['kind']} | {deps} | {status} |")
			lines.append("")
		(TASKS / "хвилі.md").write_text("\n".join(lines), encoding="utf-8")
		print(f"waves: {len(waves)} → tasks/хвилі.md")
	return 1 if errors else 0


if __name__ == "__main__":
	sys.exit(main(sys.argv[1:]))
