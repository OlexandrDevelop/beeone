#!/usr/bin/env python3
"""Run a single test module/file via bench run-tests inside frappe container.
Measures time of each test and fails if any test exceeds 40.0 seconds.
"""

import os
import re
import subprocess
import sys
import time

MAX_TEST_DURATION = 40.0


def container_running(name):
    res = subprocess.run(
        ["docker", "ps", "--filter", f"name=^{name}$", "--format", "{{.Names}}"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    return name in res.stdout.split()


def leased_stack():
    """Pool stack leased by this worktree (dev/stack.sh lease), or None."""
    config_dir = os.path.join(os.path.expanduser("~"), ".config", "beeone_app")
    pool_dir = os.environ.get("HF_POOL_DIR", os.path.join(config_dir, "pool"))
    prefix = os.environ.get("HF_POOL_PREFIX", "pool")
    roots = {os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))}
    res = subprocess.run(["git", "rev-parse", "--show-toplevel"], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True)
    if res.returncode == 0 and res.stdout.strip():
        roots.add(os.path.realpath(res.stdout.strip()))
    try:
        names = sorted(os.listdir(pool_dir))
    except OSError:
        return None
    for fname in names:
        if not fname.endswith(".lease"):
            continue
        try:
            with open(os.path.join(pool_dir, fname)) as f:
                path = f.readline().strip()
        except OSError:
            continue
        if path and os.path.realpath(path) in roots:
            stack = fname[: -len(".lease")]
            if stack.startswith(prefix):
                return stack
    return None


def resolve_container_and_site():
    """Pick the frappe container.

    HF_STACK is an explicit override. Otherwise the pool stack leased by this
    worktree is used; without a lease a free pool stack is leased (waiting up to
    HF_POOL_WAIT). Never hf_dev: the merge stage uses it.
    """
    site_name = os.environ.get("SITE_NAME", "hf-test.localhost")

    hf_stack = os.environ.get("HF_STACK")
    if hf_stack:
        return f"hf_{hf_stack}-frappe-1", site_name

    leased = leased_stack()
    if not leased:
        leased = lease_stack()
    return f"hf_{leased}-frappe-1", site_name


def worktree_root():
    return os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def stack_sh(*args):
    return subprocess.run([os.path.join(os.path.dirname(os.path.abspath(__file__)), "stack.sh"), *args],
                          stdout=subprocess.PIPE, text=True)


def lease_stack():
    """Take a free pool stack for this worktree (waits up to HF_POOL_WAIT)."""
    res = stack_sh("lease", worktree_root())
    name = res.stdout.strip().splitlines()[-1] if res.stdout.strip() else ""
    if res.returncode != 0 or not name:
        print("Error: could not lease a pool stack; not falling back to hf_dev", file=sys.stderr)
        sys.exit(res.returncode or 1)
    return name


def parse_module(target: str) -> str:
    target = target.strip()
    if target.endswith(".py"):
        # e.g. beeone_app/tests/core/test_fnd_002_stack.py -> beeone_app.tests.core.test_fnd_002_stack
        target = target[:-3].replace("/", ".").replace("\\", ".")
        if target.startswith("."):
            target = target.lstrip(".")
    return target


def run_test(module: str, container: str, site: str):
    # Command to run bench inside container
    # Using python script inside container to hook into runner or execute unittest with durations
    # Let's inspect bench run-tests output format:
    # Frappe's TestResult prints:
    #    ✔  test_name (0.123s) or without seconds if fast, or with custom runner
    # We run bench run-tests --module <module> inside the container and also enforce per-test timing.
    bench_cmd = f"bench --site {site} run-tests --module {module}"
    runner_script = f"""
import sys, time, unittest
import frappe
from frappe.testing.environment import _initialize_test_environment, _cleanup_after_tests
from frappe.testing import TestConfig, TestRunner, discover_module_tests

site = "{site}"
module_name = "{module}"
max_duration = {MAX_TEST_DURATION}

frappe.init(site)
if not frappe.conf.allow_tests:
    print("Testing is disabled for site!", file=sys.stderr)
    sys.exit(1)

test_config = TestConfig()
_initialize_test_environment(site, test_config)

class TimingTestResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.test_timings = []
        self.slow_tests = []

    def startTest(self, test):
        self._test_start = time.monotonic()
        super().startTest(test)

    def stopTest(self, test):
        super().stopTest(test)
        elapsed = time.monotonic() - self._test_start
        name = str(test)
        self.test_timings.append((name, elapsed))
        print(f"TEST: {{name}} - {{elapsed:.3f}}s")
        sys.stdout.flush()
        if elapsed > max_duration:
            self.slow_tests.append((name, elapsed))

try:
    runner = TestRunner(cfg=test_config)
    discover_module_tests(module_name, runner, "beeone_app")

    total_run = 0
    total_skipped = 0
    total_failures = 0
    total_errors = 0
    slow_found = []

    for app, category, suite in runner.iterRun():
        stream = unittest.runner._WritelnDecorator(sys.stdout)
        result = TimingTestResult(stream=stream, descriptions=True, verbosity=2)
        suite.run(result)
        result.printErrors()
        total_run += result.testsRun
        total_skipped += len(result.skipped)
        total_failures += len(result.failures)
        total_errors += len(result.errors)
        slow_found.extend(result.slow_tests)

    print("-" * 50)
    print("Test run completed.")
    if slow_found:
        print(f"FAILED: {{len(slow_found)}} test(s) exceeded max duration of {{max_duration}}s:")
        for name, elapsed in slow_found:
            print(f"  SLOW: {{name}} took {{elapsed:.3f}}s (> {{max_duration}}s)")
        sys.exit(2)

    if total_run == 0 or total_skipped:
        print(f"FAILED: {{total_run}} executed, {{total_skipped}} skipped; complete evidence required")
        sys.exit(1)

    if total_failures > 0 or total_errors > 0:
        print(f"FAILED: {{total_failures}} failures, {{total_errors}} errors")
        sys.exit(1)

    print("ALL TESTS PASSED within duration limits.")
    sys.exit(0)
finally:
    _cleanup_after_tests()
"""

    docker_exec_cmd = [
        "docker", "exec", "-i",
        "-w", "/home/frappe/data/frappe-bench/sites",
        container,
        "/home/frappe/data/frappe-bench/env/bin/python", "-c", runner_script
    ]

    p = subprocess.run(docker_exec_cmd, text=True)
    return p.returncode


def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <файл або модуль тестів>")
        sys.exit(1)

    raw_arg = sys.argv[1]
    module = parse_module(raw_arg)
    container, site = resolve_container_and_site()
    if not os.environ.get("HF_STACK"):
        # bring the leased stack up and switch it to this code (no-op when current)
        rc = subprocess.run([os.path.join(os.path.dirname(os.path.abspath(__file__)), "stack.sh"),
                             "use", worktree_root()]).returncode
        if rc != 0:
            sys.exit(rc)

    print(f">> Running tests for {module} on container {container} (site: {site})...")
    rc = run_test(module, container, site)
    sys.exit(rc)


if __name__ == "__main__":
    main()
