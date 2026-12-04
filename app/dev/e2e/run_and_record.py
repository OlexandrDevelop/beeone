#!/usr/bin/env python3
"""Run full e2e test suite, parse results, record them in repository docs, and push to GitHub."""

import datetime
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

WORKTREE_DIR = Path("/home/dev/.beebox-server/data/worktrees/erp/e2e.hivefirm")
REPO_DIR = Path("/home/dev/projects/HiveFirm")
OUT_DIR = Path("/tmp/hf-e2e")

def run_command(cmd, cwd=None):
    print(f">> Executing: {' '.join(cmd) if isinstance(cmd, list) else cmd}")
    res = subprocess.run(cmd, cwd=cwd, text=True)
    return res.returncode

def main():
    print("=== Starting Full E2E Test Suite Run ===")
    start_time = datetime.datetime.now(datetime.timezone.utc)
    
    # Run playwright test suite via run.sh
    # Note: we execute run.sh test
    cmd = ["./dev/e2e/run.sh", "test"]
    exit_code = run_command(cmd, cwd=WORKTREE_DIR)
    print(f">> Playwright finished with exit code {exit_code}")
    
    # Parse junit.xml
    junit_file = OUT_DIR / "junit.xml"
    snapshot_file = OUT_DIR / "snapshot.json"
    
    snapshot_data = {}
    if snapshot_file.is_file():
        try:
            snapshot_data = json.loads(snapshot_file.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"Warning: could not parse snapshot.json: {e}")
            
    total_tests = 0
    total_failures = 0
    total_skipped = 0
    total_errors = 0
    total_time = 0.0
    suites = []
    
    if junit_file.is_file():
        try:
            tree = ET.parse(junit_file)
            root = tree.getroot()
            total_tests = int(root.attrib.get("tests", 0))
            total_failures = int(root.attrib.get("failures", 0))
            total_skipped = int(root.attrib.get("skipped", 0))
            total_errors = int(root.attrib.get("errors", 0))
            total_time = float(root.attrib.get("time", 0.0))
            
            for suite_el in root.findall("testsuite"):
                s_name = suite_el.attrib.get("name", "")
                s_tests = int(suite_el.attrib.get("tests", 0))
                s_failures = int(suite_el.attrib.get("failures", 0))
                s_skipped = int(suite_el.attrib.get("skipped", 0))
                s_errors = int(suite_el.attrib.get("errors", 0))
                s_time = float(suite_el.attrib.get("time", 0.0))
                
                cases = []
                for case_el in suite_el.findall("testcase"):
                    c_name = case_el.attrib.get("name", "")
                    c_time = float(case_el.attrib.get("time", 0.0))
                    c_status = "passed"
                    c_failure_msg = ""
                    if case_el.find("failure") is not None:
                        c_status = "failed"
                        c_failure_msg = (case_el.find("failure").text or "").strip()[:200]
                    elif case_el.find("skipped") is not None:
                        c_status = "skipped"
                    elif case_el.find("error") is not None:
                        c_status = "error"
                        c_failure_msg = (case_el.find("error").text or "").strip()[:200]
                    cases.append({
                        "name": c_name,
                        "time": c_time,
                        "status": c_status,
                        "msg": c_failure_msg,
                    })
                suites.append({
                    "name": s_name,
                    "tests": s_tests,
                    "failures": s_failures,
                    "skipped": s_skipped,
                    "errors": s_errors,
                    "time": s_time,
                    "cases": cases,
                })
        except Exception as e:
            print(f"Error parsing junit.xml: {e}")
    else:
        print("Warning: junit.xml not found")
        
    passed_tests = total_tests - total_failures - total_errors - total_skipped
    
    hivefirm_sha = snapshot_data.get("hivefirm", "")
    beeone_sha = snapshot_data.get("beeone", "")
    site_url = snapshot_data.get("site", "")
    started_iso = snapshot_data.get("started", start_time.isoformat())
    finished_iso = snapshot_data.get("finished", datetime.datetime.now(datetime.timezone.utc).isoformat())
    bugs = snapshot_data.get("bugs", [])
    
    # Generate markdown report
    md = []
    md.append("# Результати повного прогону e2e-тестів HiveFirm\n")
    md.append(f"**Дата прогону**: {started_iso} — {finished_iso}  ")
    md.append(f"**HiveFirm commit**: `{hivefirm_sha}`  ")
    md.append(f"**BeeOne commit**: `{beeone_sha}`  ")
    md.append(f"**Сайт**: `{site_url}`  \n")
    
    md.append("## Підсумок\n")
    md.append("| Всього тестів | Успішно (Passed) | Падінь (Failed) | Помилок (Errors) | Пропущено (Skipped) | Тривалість |")
    md.append("|---|---|---|---|---|---|")
    md.append(f"| {total_tests} | {passed_tests} | {total_failures} | {total_errors} | {total_skipped} | {total_time:.1f} с |\n")
    
    if bugs:
        md.append("## Дефекти (BUG annotations)\n")
        md.append("| ID дефекту | Сценарій | Файл | Результат |")
        md.append("|---|---|---|---|")
        for b in bugs:
            md.append(f"| {b.get('id', '')} | {b.get('test', '')} | {b.get('file', '')} | {b.get('outcome', '')} |")
        md.append("")
        
    md.append("## Деталізація за тестовими наборами (Test Suites)\n")
    md.append("| Набір (Suite) | Всього | Успішно | Падінь | Помилок | Час, с |")
    md.append("|---|---|---|---|---|---|")
    for s in suites:
        s_passed = s['tests'] - s['failures'] - s['errors'] - s['skipped']
        md.append(f"| `{s['name']}` | {s['tests']} | {s_passed} | {s['failures']} | {s['errors']} | {s['time']:.1f} |")
    md.append("")
    
    if total_failures > 0 or total_errors > 0:
        md.append("## Невдалі тести\n")
        for s in suites:
            for c in s["cases"]:
                if c["status"] in ("failed", "error"):
                    md.append(f"- **{c['name']}** (`{s['name']}`) — {c['status']}")
                    if c["msg"]:
                        md.append(f"  ```\n  {c['msg']}\n  ```")
        md.append("")
        
    report_content = "\n".join(md)
    
    # Write report and junit into repository
    docs_dir = REPO_DIR / "docs" / "тестування"
    docs_dir.mkdir(parents=True, exist_ok=True)
    report_path = docs_dir / "результати-e2e.md"
    report_path.write_text(report_content, encoding="utf-8")
    print(f">> Wrote report to {report_path}")
    
    if junit_file.is_file():
        dest_junit = docs_dir / "e2e-junit.xml"
        dest_junit.write_text(junit_file.read_text(encoding="utf-8"), encoding="utf-8")
        print(f">> Copied junit to {dest_junit}")
        
    # Also write to worktree so both repositories have it
    wt_docs_dir = WORKTREE_DIR / "docs" / "тестування"
    wt_docs_dir.mkdir(parents=True, exist_ok=True)
    (wt_docs_dir / "результати-e2e.md").write_text(report_content, encoding="utf-8")
    if junit_file.is_file():
        (wt_docs_dir / "e2e-junit.xml").write_text(junit_file.read_text(encoding="utf-8"), encoding="utf-8")
        
    # Git add, commit, push
    git_add_cmd = ["git", "add", "docs/тестування/результати-e2e.md"]
    if junit_file.is_file():
        git_add_cmd.append("docs/тестування/e2e-junit.xml")
    run_command(git_add_cmd, cwd=REPO_DIR)
    
    commit_msg = f"test(e2e): record full e2e test suite run results ({passed_tests}/{total_tests} passed)"
    git_commit_cmd = ["git", "commit", "-m", commit_msg]
    run_command(git_commit_cmd, cwd=REPO_DIR)
    
    git_push_cmd = ["git", "push", "origin", "main"]
    push_code = run_command(git_push_cmd, cwd=REPO_DIR)
    print(f">> Git push exit code: {push_code}")
    
    # Release stack
    release_cmd = ["./dev/stack.sh", "release", str(WORKTREE_DIR)]
    run_command(release_cmd, cwd=WORKTREE_DIR)
    
    print("=== Finished Full E2E Test Suite Run ===")
    return exit_code

if __name__ == "__main__":
    sys.exit(main())
