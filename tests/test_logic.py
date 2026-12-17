import asyncio
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from logic import (  # noqa: E402
    MAX_SOURCE_TEXT,
    NO_EMAIL_TEXT,
    SAVE_ERROR_TEXT,
    build_records,
    moscow_timestamp,
    normalize_username,
    process_text,
    success_text,
)
from storage import LocalJsonlStorage  # noqa: E402


class FakeStorage:
    sheet_name = "Задача 2"

    def __init__(self, fail=False):
        self.records = []
        self.fail = fail

    async def save(self, records):
        if self.fail:
            raise RuntimeError("network down")
        self.records.extend(records)
        return len(records)

    async def check(self):
        return "ok"


class LogicTests(unittest.TestCase):
    def test_moscow_timestamp(self):
        moment = datetime(2026, 12, 17, 18, 5, 9, tzinfo=timezone.utc)
        self.assertEqual(moscow_timestamp(moment), "17.12.2026 21:05:09 МСК")

    def test_normalize_username(self):
        self.assertEqual(normalize_username("ivan"), "@ivan")
        self.assertEqual(normalize_username("@ivan"), "@ivan")
        self.assertEqual(normalize_username(None), "—")
        self.assertEqual(normalize_username(""), "—")

    def test_build_records(self):
        records = build_records(
            "Клиент: a@example.com и b@example.org",
            user_id=42,
            username="manager",
            full_name="Иван Менеджер",
            timestamp="17.12.2026 21:05:09 МСК",
        )
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].as_row(), [
            "17.12.2026 21:05:09 МСК",
            "42",
            "@manager",
            "Иван Менеджер",
            "a@example.com",
            "Клиент: a@example.com и b@example.org",
        ])
        self.assertEqual(records[1].email, "b@example.org")

    def test_source_text_is_trimmed(self):
        records = build_records(
            "x" * (MAX_SOURCE_TEXT + 500) + " test@example.com",
            user_id=1,
            username=None,
            full_name="",
            timestamp="now",
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].email, "test@example.com")
        self.assertEqual(len(records[0].source_text), MAX_SOURCE_TEXT + 1)
        self.assertTrue(records[0].source_text.endswith("…"))
        self.assertEqual(records[0].full_name, "—")

    def test_success_text(self):
        self.assertEqual(
            success_text(["a@example.com"], "Задача 2"),
            "Готово: a@example.com сохранён на лист «Задача 2».",
        )
        many = [f"u{i}@example.com" for i in range(12)]
        text = success_text(many, "Задача 2")
        self.assertIn("сохранено адресов — 12", text)
        self.assertIn("u9@example.com", text)
        self.assertNotIn("u10@example.com", text)
        self.assertIn("…и ещё 2.", text)

    def test_process_text_saves_valid_email(self):
        storage = FakeStorage()
        result = asyncio.run(process_text(
            "Почта клиента: Client@Example.com",
            user_id=7,
            username="user7",
            full_name="Пользователь",
            storage=storage,
            moment=datetime(2026, 12, 17, 18, 0, 0, tzinfo=timezone.utc),
        ))
        self.assertTrue(result.ok)
        self.assertEqual(result.saved, 1)
        self.assertEqual(result.emails, ["client@example.com"])
        self.assertIn("client@example.com", result.reply)
        self.assertEqual(storage.records[0].timestamp, "17.12.2026 21:00:00 МСК")
        self.assertEqual(storage.records[0].username, "@user7")

    def test_process_text_without_email(self):
        storage = FakeStorage()
        result = asyncio.run(process_text(
            "Добрый день, просто сообщение", user_id=1, username=None,
            full_name="Гость", storage=storage,
        ))
        self.assertFalse(result.ok)
        self.assertEqual(result.reply, NO_EMAIL_TEXT)
        self.assertEqual(storage.records, [])

    def test_process_text_storage_failure(self):
        storage = FakeStorage(fail=True)
        result = asyncio.run(process_text(
            "a@example.com", user_id=1, username=None, full_name="Гость", storage=storage,
        ))
        self.assertFalse(result.ok)
        self.assertEqual(result.reply, SAVE_ERROR_TEXT)

    def test_process_text_with_local_storage(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = LocalJsonlStorage(Path(tmp) / "emails.jsonl")
            result = asyncio.run(process_text(
                "Два адреса: one@example.com, two@example.org",
                user_id=99, username="tester", full_name="Тест Тестов",
                storage=storage,
            ))
            self.assertTrue(result.ok)
            self.assertEqual(result.saved, 2)
            lines = storage.path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertIn("one@example.com", lines[0])
            self.assertIn("two@example.org", lines[1])


if __name__ == "__main__":
    unittest.main()
