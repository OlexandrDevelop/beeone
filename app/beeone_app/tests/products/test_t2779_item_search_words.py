# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2779: the quick search of the items finds several words in any order (products/item_search.py)."""

from beeone_app.products.item_search import search_link
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.products import make_item


class TestItemSearchWords(BeeOneTestCase):
    def _found(self, txt):
        return [row[0] for row in search_link("Item", txt, "name", 0, 20, {})]

    def test_words_in_any_order(self):
        tag = make_tag()
        item = make_item(item_name=f"Штукатурка гіпсова KNAUF {tag} 25кг").name
        for txt in (f"knauf {tag}", f"{tag} штукатурка", f"25кг гіпсова {tag}"):
            with self.subTest(txt=txt):
                self.assertIn(item, self._found(txt))
        self.assertNotIn(item, self._found(f"{tag} цемент"))

    def test_one_word_as_before(self):
        tag = make_tag()
        item = make_item(item_name=f"Грунтовка {tag}").name
        self.assertIn(item, self._found(tag))
