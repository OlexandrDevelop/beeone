import importlib.util
import tempfile
import unittest
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("implementation_checker", Path(__file__).parents[1] / "check_implementation.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class ContractTests(unittest.TestCase):
    def test_document_types(self):
        self.assertEqual(checker.allowed_types("Рядок(9)"), {"Data", "Small Text"})
        self.assertEqual(checker.allowed_types("Число(3,0)"), {"Int"})
        self.assertEqual(checker.allowed_types("Невідомий тип"), set())

    def test_escaped_pipe(self):
        text = "## Структура\n| Назва | Ідентифікатор | Тип |\n|---|---|---|\n| A | `source` | Перелік: A \\| B |"
        self.assertEqual(checker.field_tables(text), [("Структура", "source", "Перелік: A \\| B")])

    def test_empty_repository_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("No implemented DocTypes discovered", checker.inspect(Path(tmp))[1])

    def test_source_mutation_and_unreviewed_permissions_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def write(path, text):
                p = root / path
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            rel = "beeone_app/demo/doctype/demo/demo.json"
            write(rel, json.dumps({"name": "Demo", "fields": [{"fieldname": "title", "fieldtype": "Data", "length": 9}]}))
            write("tasks/demo/D-001.md", f"---\nid: D-001\nkind: structure\ndocs: demo.md\nfiles: {rel}\ntests: test_demo.py\n---\n")
            write("test_demo.py", "# evidence requires actual CI run\n")
            source = "## Поля\n| Назва | Ідентифікатор | Тип |\n|---|---|---|\n| Назва | `title` | Рядок(9) |\n"
            write("docs/demo.md", source)
            rows, errors = checker.inspect(root)
            self.assertTrue(any("Permissions" in e for e in errors))
            write("tasks/implementation_reviews.json", json.dumps({"Demo": {"digest": rows[0]["digest"], "author": "dev", "reviewer": "reviewer", "runtime_evidence": "CI run URL", "review_url": "PR review URL"}}))
            self.assertEqual(checker.inspect(root)[1], [])
            write("docs/demo.md", source.replace("`title`", "`required_name`"))
            errors = checker.inspect(root)[1]
            self.assertTrue(any("Missing documented field: required_name" in e for e in errors))
            self.assertTrue(any("Permissions" in e for e in errors))
            write("docs/demo.md", source.replace("Рядок(9)", "Число(3,0)"))
            self.assertTrue(any("Type mismatch" in e for e in checker.inspect(root)[1]))
            write("docs/demo.md", source.replace("| Тип |", "| Тип | Обов'язкове |").replace("| Рядок(9) |", "| Рядок(9) | так |"))
            self.assertTrue(any("Required mismatch" in e for e in checker.inspect(root)[1]))

    def test_enum_options_come_from_docs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "перерахування.md").write_text("## Kind (`kind`)\n| Значення | Ідентифікатор |\n|---|---|\n| A | `a` |\n| B | `b` |\n")
            self.assertEqual(checker.enum_options(root / "demo.md", "Перерахування: Kind (перерахування.md)"), ["a", "b"])




if __name__ == "__main__":
    unittest.main()
