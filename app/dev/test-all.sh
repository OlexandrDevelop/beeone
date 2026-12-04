#!/usr/bin/env python3
"""Run all beeone_app tests (beeone_app/tests/**/test_*.py) and print summary:
пройшло / впало / повільні.
"""

import glob
import os
import subprocess
import sys
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
TEST_SH = os.path.join(SCRIPT_DIR, "test.sh")


def main():
    test_pattern = os.path.join(REPO_ROOT, "beeone_app", "tests", "**", "test_*.py")
    test_files = sorted(glob.glob(test_pattern, recursive=True))

    if not test_files:
        print(f"No test files found matching: {test_pattern}")
        sys.exit(1)

    print(f">> Found {len(test_files)} test file(s) to run.")

    passed_count = 0
    failed_count = 0
    slow_count = 0

    results = []

    for tf in test_files:
        rel_path = os.path.relpath(tf, REPO_ROOT)
        print(f"\n==========================================")
        print(f"Running: {rel_path}")
        print(f"==========================================")

        start = time.time()
        p = subprocess.run([TEST_SH, rel_path], cwd=REPO_ROOT)
        duration = time.time() - start

        if p.returncode == 0:
            status = "PASSED"
            passed_count += 1
        elif p.returncode == 2:
            status = "SLOW"
            slow_count += 1
            failed_count += 1
        else:
            status = "FAILED"
            failed_count += 1

        results.append((rel_path, status, duration))

    print("\n" + "=" * 50)
    print("ПІДСУМОК (SUMMARY):")
    print(f"  Пройшло (passed):   {passed_count}")
    print(f"  Впало (failed):     {failed_count}")
    print(f"  Повільні (slow):    {slow_count}")
    print("=" * 50)

    for path, status, dur in results:
        print(f"  [{status}] {path} ({dur:.2f}s)")

    if failed_count > 0:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
