"""Every standard print format has its template where the core looks for it: print_format/<scrub(name)>/<scrub(name)>.html
(2026-12-29: «Акт наданих послуг» and the invoice of the act did not print — TemplateNotFoundError)."""

import glob
import json
import os
import unittest

APP = os.path.join(os.path.dirname(__file__), "..", "..")


def scrub(name):
    return name.replace(" ", "_").replace("-", "_").lower()


class TestPrintFormatFiles(unittest.TestCase):
    def test_folder_is_the_scrubbed_name(self):
        paths = glob.glob(os.path.join(APP, "*", "print_format", "*", "*.json"))
        self.assertGreater(len(paths), 100)
        wrong = []
        for path in paths:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
            if doc.get("html") or doc.get("format_data"):
                continue  # the template is in the record itself
            name = scrub(doc["name"])
            folder = os.path.dirname(path)
            if os.path.basename(folder) != name or not os.path.exists(os.path.join(folder, f"{name}.html")):
                wrong.append(os.path.relpath(path, APP))
        self.assertEqual(wrong, [])
