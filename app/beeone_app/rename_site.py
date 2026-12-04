"""Переведення наявного сайту з застосунку `hivefirm` на `beeone_app` (T-2726, один продукт BeeOne).

Застосунок перейменовано в коді; сайт, що його встановлював під старою назвою, не стартує, доки база, `apps.txt` і
`site_config.json` називають застосунок по-старому. Скрипт виконується ДО `bench migrate`, без завантаження хуків
застосунків (лише з'єднання з базою):

	cd frappe-bench/sites && ../env/bin/python -m beeone_app.rename_site <site> [--dry]

Що змінюється (повторний запуск нічого не змінює):
- `apps.txt` бенча і `installed_apps` у `site_config.json`: hivefirm → beeone_app; ключі конфігурації `hivefirm_*` → `beeone_*`;
- «Installed Application», «Module Def»: назва застосунку;
- «Patch Log», «Scheduled Job Type», «Report Kind», «Sequence»: шляхи методів `hivefirm.…` → `beeone_app.…`;
- «DefaultValue»: ключі `hivefirm_…` → `beeone_…`;
- DocType «HiveFirm Settings» → «BeeOne Settings»: точний збіг значення в усіх текстових колонках (назва DocType, parent /
  parenttype, doctype у Singles, ref_doctype тощо).
Не змінюються: e-mail і імена користувачів, журнали помилок, історія версій, тексти — лише назви, якими користується код.
"""

import json
import os
import sys

OLD, NEW = "hivefirm", "beeone_app"
OLD_SETTINGS, NEW_SETTINGS = "HiveFirm Settings", "BeeOne Settings"
METHOD_COLUMNS = (
	("tabPatch Log", "patch"),
	("tabScheduled Job Type", "method"),
	("tabReport Kind", "generator"),
	("tabSequence", "restore_method"),
)


def _rename_list_file(path, dry):
	if not os.path.exists(path):
		return 0
	lines = open(path).read().splitlines()
	new = [NEW if line.strip() == OLD else line for line in lines]
	if new != lines and not dry:
		open(path, "w").write("\n".join(new) + "\n")
	return int(new != lines)


def _rename_config(path, dry):
	conf = json.load(open(path))
	changed = {}
	apps = conf.get("installed_apps")
	if isinstance(apps, list) and OLD in apps:
		conf["installed_apps"] = [NEW if a == OLD else a for a in apps]
		changed["installed_apps"] = conf["installed_apps"]
	for key in [k for k in conf if k.startswith(OLD + "_")]:
		new_key = "beeone_" + key[len(OLD) + 1:]
		conf.setdefault(new_key, conf[key])
		del conf[key]
		changed[key] = new_key
	if changed and not dry:
		json.dump(conf, open(path, "w"), indent=1, sort_keys=True)
	return changed


def _text_columns(db):
	return db.sql(
		"""select c.table_name, c.column_name from information_schema.columns c
		join information_schema.tables t on t.table_name = c.table_name and t.table_schema = c.table_schema
		where c.table_schema = current_schema() and t.table_type = 'BASE TABLE'
		and c.data_type in ('character varying', 'text')"""
	)


def run(site, dry=False):
	import frappe

	sites = os.getcwd()
	result = {"apps.txt": _rename_list_file(os.path.join(sites, "apps.txt"), dry),
		"site_config": _rename_config(os.path.join(sites, site, "site_config.json"), dry)}
	frappe.init(site=site, sites_path=sites)
	frappe.connect()
	db, counts = frappe.db, {}
	try:
		def run_sql(label, query, values=()):
			db.sql(query, values)
			counts[label] = counts.get(label, 0) + (db._cursor.rowcount or 0)

		run_sql("Installed Application", 'update "tabInstalled Application" set app_name = %s where app_name = %s', (NEW, OLD))
		run_sql("Module Def", 'update "tabModule Def" set app_name = %s where app_name = %s', (NEW, OLD))
		for table, column in METHOD_COLUMNS:
			run_sql(f"{table}.{column}", f'update "{table}" set "{column}" = regexp_replace("{column}", %s, %s, \'g\') '
				f'where "{column}" ~ %s', (r"\m" + OLD + r"\.", NEW + ".", r"\m" + OLD + r"\."))
		run_sql("DefaultValue.defkey", 'update "tabDefaultValue" set defkey = regexp_replace(defkey, %s, %s) where defkey like %s',
			("^" + OLD + "_", "beeone_", OLD + "\\_%"))
		for table, column in _text_columns(db):
			if table.startswith("__"):
				continue
			run_sql(f"{table}.{column} = {NEW_SETTINGS}", f'update "{table}" set "{column}" = %s where "{column}" = %s',
				(NEW_SETTINGS, OLD_SETTINGS))
		if db.sql('select 1 from information_schema.tables where table_name = %s', ("tab" + OLD_SETTINGS,)):
			db.sql(f'alter table "tab{OLD_SETTINGS}" rename to "tab{NEW_SETTINGS}"')
			counts["table"] = 1
		if dry:
			db.rollback()
		else:
			db.commit()
	finally:
		frappe.destroy()
	result["db"] = {k: v for k, v in counts.items() if v}
	result["dry"] = dry
	print(json.dumps(result, ensure_ascii=False, indent=1))
	return result


if __name__ == "__main__":
	run(sys.argv[1], dry="--dry" in sys.argv[2:])
