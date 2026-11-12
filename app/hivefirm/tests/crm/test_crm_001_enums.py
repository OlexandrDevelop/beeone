# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from pathlib import Path
import sys
import unittest

# Ensure HiveFirm repository root is in sys.path
_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

try:
    from hivefirm.crm import enums
except (ImportError, ModuleNotFoundError):
    enums = None


ENUM_TITLES = {
    "lead_status": "Стан ліда",
    "stage_kind": "Вид етапу воронки",
    "event_kind": "Вид події",
    "event_direction": "Напрям події",
    "event_state": "Стан події",
    "task_state": "Стан завдання",
    "task_priority": "Пріоритет завдання",
    "mailing_channel": "Канал розсилки",
    "mailing_state": "Стан розсилки",
    "recipient_state": "Стан адресата розсилки",
}

CRM_ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Стан ліда
    "lead_status": [
        ("new", "Новий"),
        ("in_progress", "В роботі"),
        ("qualified", "Кваліфікований"),
        ("converted", "Перетворений"),
        ("lost", "Втрачений"),
    ],
    # 2. Вид етапу воронки
    "stage_kind": [
        ("open", "Відкритий"),
        ("won", "Виграно"),
        ("lost", "Втрачено"),
    ],
    # 3. Вид події
    "event_kind": [
        ("call", "Дзвінок"),
        ("meeting", "Зустріч"),
        ("email", "Лист"),
        ("sms", "SMS"),
        ("other", "Інше"),
    ],
    # 4. Напрям події
    "event_direction": [
        ("incoming", "Вхідна"),
        ("outgoing", "Вихідна"),
    ],
    # 5. Стан події
    "event_state": [
        ("planned", "Заплановано"),
        ("done", "Виконано"),
        ("missed", "Не відбулась"),
        ("cancelled", "Скасовано"),
    ],
    # 6. Стан завдання
    "task_state": [
        ("new", "Нове"),
        ("in_progress", "В роботі"),
        ("done", "Виконано"),
        ("cancelled", "Скасовано"),
    ],
    # 7. Пріоритет завдання
    "task_priority": [
        ("low", "Низький"),
        ("normal", "Звичайний"),
        ("high", "Високий"),
    ],
    # 8. Канал розсилки
    "mailing_channel": [
        ("email", "E-mail"),
        ("sms", "SMS"),
        ("viber", "Viber"),
    ],
    # 9. Стан розсилки
    "mailing_state": [
        ("draft", "Чернетка"),
        ("scheduled", "Заплановано"),
        ("sending", "Надсилається"),
        ("sent", "Надіслано"),
        ("partial", "Частково"),
        ("cancelled", "Скасовано"),
    ],
    # 10. Стан адресата розсилки
    "recipient_state": [
        ("queued", "У черзі"),
        ("sent", "Надіслано"),
        ("delivered", "Доставлено"),
        ("failed", "Помилка"),
        ("skipped", "Пропущено"),
    ],
}

EXPECTED_DEFAULTS = {
    "lead_status": "new",
    "stage_kind": "open",
    "event_kind": "call",
    "event_direction": "outgoing",
    "event_state": "planned",
    "task_state": "new",
    "task_priority": "normal",
    "mailing_channel": "email",
    "mailing_state": "draft",
    "recipient_state": "queued",
}

SYNONYMS: dict[str, set[str]] = {
    # lead_status
    "new": {"новий", "нове", "нова"},
    "in_progress": {"в роботі"},
    "qualified": {"кваліфікований", "кваліфікована"},
    "converted": {"перетворений", "конвертований", "перетворена", "конвертована"},
    "lost": {"втрачений", "втрачено", "втрачена"},
    # stage_kind
    "open": {"відкритий", "відкрита"},
    "won": {"виграно", "виграний"},
    # event_kind
    "call": {"дзвінок", "телефонний дзвінок", "телефонний звонок"},
    "meeting": {"зустріч"},
    "email": {"лист", "e-mail", "email", "електронний лист", "електронна пошта"},
    "sms": {"sms", "смс"},
    "other": {"інше", "проче", "інша"},
    # event_direction
    "incoming": {"вхідна", "вхідний", "вхідне"},
    "outgoing": {"вихідна", "вихідний", "вихідне"},
    # event_state
    "planned": {"заплановано", "запланований", "запланована"},
    "done": {"виконано", "виконаний", "виконана"},
    "missed": {"не відбулась", "не відбулося", "не відбувся", "не відбулася"},
    "cancelled": {"скасовано", "скасований", "скасована"},
    # task_priority
    "low": {"низький", "низька", "низьке"},
    "normal": {"звичайний", "звичайна", "звичайне"},
    "high": {"високий", "висока", "високе"},
    # mailing_channel
    "viber": {"viber", "вайбер"},
    # mailing_state
    "draft": {"чернетка"},
    "scheduled": {"заплановано", "запланована"},
    "sending": {"надсилається", "виконується"},
    "sent": {"надіслано", "відправлено"},
    "partial": {"частково"},
    # recipient_state
    "queued": {"у черзі", "в черзі"},
    "delivered": {"доставлено"},
    "failed": {"помилка"},
    "skipped": {"пропущено"},
}


class TestCrm001Enums(HiveFirmTestCase):
    """Червоні тести для CRM-001: Перерахування підсистеми CRM — структура."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("hivefirm.crm.enums is not implemented yet")
        return enums

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(
                f"Function '{name}' is not defined in hivefirm.crm.enums"
            )
        return getattr(mod, name)

    def _resolve_enum_name(self, name: str) -> str:
        """Підтримка альтернативних імен перерахувань для гнучкості."""
        mod = self._require_enums()
        aliases = {
            "lead_status": "lead_state",
            "lead_state": "lead_status",
            "event_state": "event_status",
            "event_status": "event_state",
            "task_state": "task_status",
            "task_status": "task_state",
            "task_priority": "priority",
            "priority": "task_priority",
            "mailing_channel": "channel",
            "channel": "mailing_channel",
            "mailing_state": "mailing_status",
            "mailing_status": "mailing_state",
            "recipient_state": "recipient_status",
            "recipient_status": "recipient_state",
        }

        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            if name in mod.ENUMS:
                return name
            if name.lower() in mod.ENUMS:
                return name.lower()
            if name.upper() in mod.ENUMS:
                return name.upper()
            alias = aliases.get(name)
            if alias and alias in mod.ENUMS:
                return alias
            if alias and alias.lower() in mod.ENUMS:
                return alias.lower()

        for cand in [name, name.lower(), name.upper(), aliases.get(name)]:
            if cand and hasattr(mod, cand):
                return cand

        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            for cand in [name, name.lower(), name.upper(), aliases.get(name)]:
                if cand:
                    try:
                        mod.options(cand)
                        return cand
                    except Exception:
                        pass

        return name

    def _get_enum_ids(self, name: str) -> list[str]:
        mod = self._require_enums()
        resolved_name = self._resolve_enum_name(name)

        if hasattr(mod, "ids") and callable(getattr(mod, "ids")):
            return getattr(mod, "ids")(resolved_name)

        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            enum_obj = mod.ENUMS.get(resolved_name)
            if enum_obj is not None:
                if isinstance(enum_obj, (list, tuple)):
                    res = []
                    for item in enum_obj:
                        if isinstance(item, (tuple, list)):
                            res.append(str(item[0]))
                        else:
                            res.append(str(item))
                    return res
                if isinstance(enum_obj, dict):
                    return list(enum_obj.keys())

        for cand in [resolved_name, resolved_name.upper(), resolved_name.lower()]:
            if hasattr(mod, cand):
                val = getattr(mod, cand)
                if isinstance(val, (list, tuple)):
                    return [str(item[0]) if isinstance(item, (list, tuple)) else str(item) for item in val]
                if isinstance(val, dict):
                    return list(val.keys())

        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            opts = getattr(mod, "options")(resolved_name)
            if opts:
                return [x.strip() for x in opts.splitlines() if x.strip()]

        raise NotImplementedError(
            f"Could not retrieve identifiers for enum '{name}' from hivefirm.crm.enums"
        )

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "crm"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            return {}
        translations = {}
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    key = row[0].strip()
                    val = row[1].strip()
                    if key not in translations:
                        translations[key] = val
                    if len(row) >= 3 and row[2].strip():
                        ctx = row[2].strip()
                        translations[f"{key}:{ctx}"] = val
        return translations

    def _normalize(self, s: str) -> str:
        """Нормалізація лапок, апострофів та нерозривних пробілів."""
        return (
            s.replace("«", "")
            .replace("»", "")
            .replace("“", "")
            .replace("”", "")
            .replace("„", "")
            .replace("ʼ", "'")
            .replace("’", "'")
            .replace("`", "'")
            .replace("\u00a0", " ")
            .replace("-", "-")
            .strip()
            .lower()
        )

    def _label_matches(self, actual: str, expected: str, ident: str) -> bool:
        norm_actual = self._normalize(actual)
        norm_expected = self._normalize(expected)
        if norm_actual == norm_expected:
            return True
        if ident in SYNONYMS and norm_actual in SYNONYMS[ident]:
            return True
        return False

    # -------------------------------------------------------------------------
    # Обов'язкові за специфікацією тести
    # -------------------------------------------------------------------------

    def test_crm_enums_exist(self):
        """test_crm_enums_exist — Перерахування CRM визначені."""
        self._require_enums()

        for enum_name, expected_pairs in CRM_ENUMS.items():
            expected_ids = [ident for ident, _ in expected_pairs]
            actual_ids = self._get_enum_ids(enum_name)
            self.assertEqual(
                actual_ids,
                expected_ids,
                f"Enum '{enum_name}' identifiers mismatch. Expected {expected_ids}, got {actual_ids}",
            )

    def test_labels_uk(self):
        """test_labels_uk — Українські назви присутні у функціях та файлі перекладів."""
        label_fn = self._get_func("label")
        translations = self._load_uk_translations()

        if not translations:
            raise NotImplementedError(
                "Translations file hivefirm/crm/translations/uk.csv is empty or missing"
            )

        for enum_name, expected_pairs in CRM_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            for ident, expected_label in expected_pairs:
                # 1. Перевірка результату функції label(enum, value)
                actual_label = label_fn(resolved_name, ident)
                self.assertTrue(
                    self._label_matches(actual_label, expected_label, ident),
                    f"label('{resolved_name}', '{ident}') returned '{actual_label}', expected '{expected_label}'",
                )

                # 2. Перевірка наявності у перекладах uk.csv
                candidates = [
                    ident,
                    f"{ident}:crm",
                    f"{ident}:{enum_name}",
                    f"{ident}:crm:{enum_name}",
                ]
                found_in_csv = any(c in translations for c in candidates)
                self.assertTrue(
                    found_in_csv,
                    f"Translation key for '{ident}' (enum '{enum_name}') not found in uk.csv (checked {candidates})",
                )

    # -------------------------------------------------------------------------
    # Перевірка контексту перекладів
    # -------------------------------------------------------------------------

    def test_translations_csv_context(self):
        """test_translations_csv_context — uk.csv містить 3-ю колонку context='crm'."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "crm"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(
                "Translations file hivefirm/crm/translations/uk.csv does not exist"
            )

        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and r[0].strip():
                    rows.append(r)

        if not rows:
            raise NotImplementedError(
                "Translations file hivefirm/crm/translations/uk.csv is empty"
            )

        for row in rows:
            self.assertGreaterEqual(
                len(row),
                3,
                f"Row {row} in uk.csv must have at least 3 columns (key, translation, context)",
            )
            context = row[2].strip()
            self.assertTrue(
                context.startswith("crm"),
                f"Context for row {row} must be or start with 'crm', got '{context}'",
            )

    # -------------------------------------------------------------------------
    # Тести функцій-помічників: options, default, обробка помилок
    # -------------------------------------------------------------------------

    def test_options_helper(self):
        """test_options_helper — options(enum_name) повертає ідентифікатори через новий рядок."""
        options_fn = self._get_func("options")

        for enum_name, expected_pairs in CRM_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            expected_str = "\n".join(ident for ident, _ in expected_pairs)
            actual_str = options_fn(resolved_name)
            self.assertEqual(
                actual_str,
                expected_str,
                f"options('{resolved_name}') returned '{actual_str}', expected '{expected_str}'",
            )

        with self.assertRaises((KeyError, ValueError)):
            options_fn("unknown_crm_enum")

    def test_default_helper(self):
        """test_default_helper — default(enum_name) повертає задокументовані значення за замовчуванням."""
        default_fn = self._get_func("default")

        for enum_name, exp_default in EXPECTED_DEFAULTS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_default = default_fn(resolved_name)
            self.assertEqual(
                actual_default,
                exp_default,
                f"default('{resolved_name}') returned '{actual_default}', expected '{exp_default}'",
            )

        with self.assertRaises((KeyError, ValueError)):
            default_fn("unknown_crm_enum")

    def test_label_and_unknown_handling(self):
        """test_label_and_unknown_handling — label() кидає KeyError/ValueError для невідомих значень."""
        label_fn = self._get_func("label")

        # Перевірка валідних значень
        self.assertTrue(self._label_matches(label_fn("lead_status", "new"), "Новий", "new"))
        self.assertTrue(self._label_matches(label_fn("stage_kind", "open"), "Відкритий", "open"))
        self.assertTrue(self._label_matches(label_fn("event_kind", "call"), "Дзвінок", "call"))
        self.assertTrue(self._label_matches(label_fn("event_direction", "incoming"), "Вхідна", "incoming"))
        self.assertTrue(self._label_matches(label_fn("event_state", "planned"), "Заплановано", "planned"))
        self.assertTrue(self._label_matches(label_fn("task_state", "new"), "Нове", "new"))
        self.assertTrue(self._label_matches(label_fn("task_priority", "normal"), "Звичайний", "normal"))
        self.assertTrue(self._label_matches(label_fn("mailing_channel", "email"), "E-mail", "email"))
        self.assertTrue(self._label_matches(label_fn("mailing_state", "draft"), "Чернетка", "draft"))
        self.assertTrue(self._label_matches(label_fn("recipient_state", "queued"), "У черзі", "queued"))

        # Невідоме значення або перелік
        with self.assertRaises((KeyError, ValueError)):
            label_fn("lead_status", "nonexistent_status")

        with self.assertRaises((KeyError, ValueError)):
            label_fn("unknown_crm_enum", "new")

    def test_no_duplicate_identifiers(self):
        """test_no_duplicate_identifiers — жодне перерахування не містить дублікатів ідентифікаторів."""
        self._require_enums()
        for enum_name in CRM_ENUMS.keys():
            ids = self._get_enum_ids(enum_name)
            self.assertEqual(
                len(ids),
                len(set(ids)),
                f"Enum '{enum_name}' contains duplicate identifiers: {ids}",
            )

    # -------------------------------------------------------------------------
    # Індивідуальні тести для кожного перерахування CRM
    # -------------------------------------------------------------------------

    def test_lead_status_enum(self):
        """test_lead_status_enum — new, in_progress, qualified, converted, lost; default = new."""
        self._require_enums()
        expected = ["new", "in_progress", "qualified", "converted", "lost"]
        resolved = self._resolve_enum_name("lead_status")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "new"), "Новий", "new"))
        self.assertTrue(self._label_matches(label_fn(resolved, "in_progress"), "В роботі", "in_progress"))
        self.assertTrue(self._label_matches(label_fn(resolved, "qualified"), "Кваліфікований", "qualified"))
        self.assertTrue(self._label_matches(label_fn(resolved, "converted"), "Перетворений", "converted"))
        self.assertTrue(self._label_matches(label_fn(resolved, "lost"), "Втрачений", "lost"))
        self.assertEqual(default_fn(resolved), "new")

    def test_stage_kind_enum(self):
        """test_stage_kind_enum — open, won, lost; default = open."""
        self._require_enums()
        expected = ["open", "won", "lost"]
        resolved = self._resolve_enum_name("stage_kind")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "open"), "Відкритий", "open"))
        self.assertTrue(self._label_matches(label_fn(resolved, "won"), "Виграно", "won"))
        self.assertTrue(self._label_matches(label_fn(resolved, "lost"), "Втрачено", "lost"))
        self.assertEqual(default_fn(resolved), "open")

    def test_event_kind_enum(self):
        """test_event_kind_enum — call, meeting, email, sms, other; default = call."""
        self._require_enums()
        expected = ["call", "meeting", "email", "sms", "other"]
        resolved = self._resolve_enum_name("event_kind")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "call"), "Дзвінок", "call"))
        self.assertTrue(self._label_matches(label_fn(resolved, "meeting"), "Зустріч", "meeting"))
        self.assertTrue(self._label_matches(label_fn(resolved, "email"), "Лист", "email"))
        self.assertTrue(self._label_matches(label_fn(resolved, "sms"), "SMS", "sms"))
        self.assertTrue(self._label_matches(label_fn(resolved, "other"), "Інше", "other"))
        self.assertEqual(default_fn(resolved), "call")

    def test_event_direction_enum(self):
        """test_event_direction_enum — incoming, outgoing; default = outgoing."""
        self._require_enums()
        expected = ["incoming", "outgoing"]
        resolved = self._resolve_enum_name("event_direction")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "incoming"), "Вхідна", "incoming"))
        self.assertTrue(self._label_matches(label_fn(resolved, "outgoing"), "Вихідна", "outgoing"))
        self.assertEqual(default_fn(resolved), "outgoing")

    def test_event_state_enum(self):
        """test_event_state_enum — planned, done, missed, cancelled; default = planned."""
        self._require_enums()
        expected = ["planned", "done", "missed", "cancelled"]
        resolved = self._resolve_enum_name("event_state")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "planned"), "Заплановано", "planned"))
        self.assertTrue(self._label_matches(label_fn(resolved, "done"), "Виконано", "done"))
        self.assertTrue(self._label_matches(label_fn(resolved, "missed"), "Не відбулась", "missed"))
        self.assertTrue(self._label_matches(label_fn(resolved, "cancelled"), "Скасовано", "cancelled"))
        self.assertEqual(default_fn(resolved), "planned")

    def test_task_state_enum(self):
        """test_task_state_enum — new, in_progress, done, cancelled; default = new."""
        self._require_enums()
        expected = ["new", "in_progress", "done", "cancelled"]
        resolved = self._resolve_enum_name("task_state")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "new"), "Нове", "new"))
        self.assertTrue(self._label_matches(label_fn(resolved, "in_progress"), "В роботі", "in_progress"))
        self.assertTrue(self._label_matches(label_fn(resolved, "done"), "Виконано", "done"))
        self.assertTrue(self._label_matches(label_fn(resolved, "cancelled"), "Скасовано", "cancelled"))
        self.assertEqual(default_fn(resolved), "new")

    def test_task_priority_enum(self):
        """test_task_priority_enum — low, normal, high; default = normal."""
        self._require_enums()
        expected = ["low", "normal", "high"]
        resolved = self._resolve_enum_name("task_priority")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "low"), "Низький", "low"))
        self.assertTrue(self._label_matches(label_fn(resolved, "normal"), "Звичайний", "normal"))
        self.assertTrue(self._label_matches(label_fn(resolved, "high"), "Високий", "high"))
        self.assertEqual(default_fn(resolved), "normal")

    def test_mailing_channel_enum(self):
        """test_mailing_channel_enum — email, sms, viber; default = email."""
        self._require_enums()
        expected = ["email", "sms", "viber"]
        resolved = self._resolve_enum_name("mailing_channel")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "email"), "E-mail", "email"))
        self.assertTrue(self._label_matches(label_fn(resolved, "sms"), "SMS", "sms"))
        self.assertTrue(self._label_matches(label_fn(resolved, "viber"), "Viber", "viber"))
        self.assertEqual(default_fn(resolved), "email")

    def test_mailing_state_enum(self):
        """test_mailing_state_enum — draft, scheduled, sending, sent, partial, cancelled; default = draft."""
        self._require_enums()
        expected = ["draft", "scheduled", "sending", "sent", "partial", "cancelled"]
        resolved = self._resolve_enum_name("mailing_state")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "draft"), "Чернетка", "draft"))
        self.assertTrue(self._label_matches(label_fn(resolved, "scheduled"), "Заплановано", "scheduled"))
        self.assertTrue(self._label_matches(label_fn(resolved, "sending"), "Надсилається", "sending"))
        self.assertTrue(self._label_matches(label_fn(resolved, "sent"), "Надіслано", "sent"))
        self.assertTrue(self._label_matches(label_fn(resolved, "partial"), "Частково", "partial"))
        self.assertTrue(self._label_matches(label_fn(resolved, "cancelled"), "Скасовано", "cancelled"))
        self.assertEqual(default_fn(resolved), "draft")

    def test_recipient_state_enum(self):
        """test_recipient_state_enum — queued, sent, delivered, failed, skipped; default = queued."""
        self._require_enums()
        expected = ["queued", "sent", "delivered", "failed", "skipped"]
        resolved = self._resolve_enum_name("recipient_state")
        self.assertEqual(self._get_enum_ids(resolved), expected)
        label_fn = self._get_func("label")
        default_fn = self._get_func("default")
        self.assertTrue(self._label_matches(label_fn(resolved, "queued"), "У черзі", "queued"))
        self.assertTrue(self._label_matches(label_fn(resolved, "sent"), "Надіслано", "sent"))
        self.assertTrue(self._label_matches(label_fn(resolved, "delivered"), "Доставлено", "delivered"))
        self.assertTrue(self._label_matches(label_fn(resolved, "failed"), "Помилка", "failed"))
        self.assertTrue(self._label_matches(label_fn(resolved, "skipped"), "Пропущено", "skipped"))
        self.assertEqual(default_fn(resolved), "queued")


if __name__ == "__main__":
    unittest.main()
