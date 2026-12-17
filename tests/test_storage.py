import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from storage import (  # noqa: E402
    AppsScriptStorage,
    ConfigError,
    EmailRecord,
    LocalJsonlStorage,
    SheetsStorage,
    create_storage,
)


def make_record(email="client@example.com"):
    return EmailRecord(
        timestamp="17.12.2026 21:00:00 МСК",
        user_id=123,
        username="@tester",
        full_name="Тест Тестов",
        email=email,
        source_text=f"Мой email: {email}",
    )


class StorageTests(unittest.TestCase):
    def test_record_row(self):
        row = make_record().as_row()
        self.assertEqual(row, [
            "17.12.2026 21:00:00 МСК", "123", "@tester", "Тест Тестов",
            "client@example.com", "Мой email: client@example.com",
        ])
        self.assertTrue(all(isinstance(cell, str) for cell in row))

    def test_local_storage_appends(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = LocalJsonlStorage(Path(tmp) / "nested" / "emails.jsonl")
            self.assertEqual(asyncio.run(storage.save([make_record(), make_record("two@example.org")])), 2)
            self.assertEqual(asyncio.run(storage.save([make_record("three@example.org")])), 1)
            lines = storage.path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 3)
            self.assertEqual(json.loads(lines[1])[4], "two@example.org")
            self.assertEqual(json.loads(lines[2])[4], "three@example.org")
            self.assertIn("nested/emails.jsonl", asyncio.run(storage.check()))

    def test_create_storage_local(self):
        storage = create_storage({"STORAGE": "local", "LOCAL_DB_PATH": "/tmp/x.jsonl"})
        self.assertIsInstance(storage, LocalJsonlStorage)

    def test_create_storage_sheets(self):
        storage = create_storage({
            "SPREADSHEET_ID": "sheet123",
            "GOOGLE_SERVICE_ACCOUNT_FILE": "/tmp/key.json",
            "WORKSHEET_NAME": "Задача 2",
        })
        self.assertIsInstance(storage, SheetsStorage)
        self.assertEqual(storage.spreadsheet_id, "sheet123")
        self.assertEqual(storage.sheet_name, "Задача 2")

    def test_create_storage_sheets_requires_credentials(self):
        with self.assertRaises(ConfigError):
            create_storage({"SPREADSHEET_ID": "sheet123"})

    def test_create_storage_apps_script(self):
        storage = create_storage({
            "APPS_SCRIPT_URL": "https://script.google.com/macros/s/test/exec",
            "APPS_SCRIPT_SECRET": "top-secret",
        })
        self.assertIsInstance(storage, AppsScriptStorage)
        self.assertEqual(storage.secret, "top-secret")

    def test_create_storage_empty_raises(self):
        with self.assertRaises(ConfigError):
            create_storage({})

    def test_apps_script_payload_and_mock_flow(self):
        storage = AppsScriptStorage(
            "https://script.google.com/macros/s/test/exec",
            secret="secret",
            worksheet_name="Задача 2",
        )
        records = [make_record("a@example.com"), make_record("b@example.com")]
        payload = storage.build_payload(records)
        self.assertEqual(payload["secret"], "secret")
        self.assertEqual(payload["sheet"], "Задача 2")
        self.assertEqual([row[4] for row in payload["rows"]], ["a@example.com", "b@example.com"])

        calls = []

        async def fake_post(data):
            calls.append(data)
            if data.get("ping"):
                return {"ok": True, "sheet": data.get("sheet")}
            return {"ok": True, "added": len(data.get("rows", []))}

        storage._post = fake_post
        self.assertEqual(asyncio.run(storage.save(records)), 2)
        self.assertEqual(calls[-1]["rows"][0][4], "a@example.com")
        self.assertIn("Задача 2", asyncio.run(storage.check()))
        self.assertTrue(calls[-1]["ping"])

    def test_sheets_storage_validation(self):
        with self.assertRaises(ConfigError):
            SheetsStorage("", service_account_json="{}")
        with self.assertRaises(ConfigError):
            SheetsStorage("abc")


if __name__ == "__main__":
    unittest.main()
