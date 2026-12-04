"""Запуск: bench --site <site> execute beeone_app.migration.utp.run.run --kwargs "{'path': '/home/frappe/utp-dump', 'steps': 'catalogs'}"."""

import time

import frappe

from beeone_app.migration.utp import catalogs, documents, setup
from beeone_app.migration.utp.base import Context


def run(path="/home/frappe/utp-dump", steps="setup,catalogs", only=None, limit=None, dry=False, since=None, until=None):
	frappe.flags.in_import = True
	frappe.flags.mute_emails = True
	ctx = Context(path)
	t0 = time.time()
	if "setup" in steps:
		setup.prepare(ctx)
	if "catalogs" in steps:
		for fn in catalogs.LOADERS:
			if only and "documents" not in steps and fn.__name__ not in only.split(","):
				continue
			t = time.time()
			fn(ctx)
			print(f"{fn.__name__}: {time.time() - t:.1f}s", flush=True)
		from beeone_app.migration.utp import doc_money, doc_payroll, doc_stock, doc_vat

		for fn in doc_money.LOADERS + doc_stock.LOADERS + doc_vat.LOADERS + doc_payroll.LOADERS:
			if only and "documents" not in steps and fn.__name__ not in only.split(","):
				continue
			t = time.time()
			fn(ctx)
			print(f"{fn.__name__}: {time.time() - t:.1f}s", flush=True)
	if "documents" in steps:
		documents.load(ctx, only=only.split(",") if only else None, limit=limit, dry=dry, since=since, until=until)
	if "ledger_flags" in steps:
		documents.apply_ledger_flags(ctx)
	if "marks" in steps:
		catalogs.deletion_marks(ctx)
	frappe.db.commit()
	print("stats", ctx.stats)
	print(f"errors {len(ctx.errors)}, {time.time() - t0:.0f}s")
	with open(path.rstrip("/") + "-errors.txt", "w") as fh:
		fh.write("\n".join(ctx.errors))
