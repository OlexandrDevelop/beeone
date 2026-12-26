"""Registry-card hints of the AI commands: synonyms, examples and hidden flags (T-3106).

Data only; the core (hook ``beeone_ai_cards``) merges it into the capability registry.
Format of ``cards.json``: ``{card_id: {"synonyms": [...], "kind": "...", "hidden": true, "opens": "<DocType>", "examples": [...]}}``
where ``card_id`` is ``doc:<DocType>`` | ``report:<Report>`` | ``page:<page name>``.
"""

import json
import os

_FILE = os.path.join(os.path.dirname(__file__), "cards.json")


def cards():
	with open(_FILE, encoding="utf-8") as f:
		return json.load(f)
