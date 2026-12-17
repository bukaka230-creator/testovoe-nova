import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from emails import extract_emails, normalize_email  # noqa: E402


class ExtractEmailsTests(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(extract_emails("Мой email: client@example.com"), ["client@example.com"])

    def test_multiple_with_punctuation_and_name(self):
        text = "Иван <ivan.petrov+billing@sub.example.ru>, Анна — anna@site.io."
        self.assertEqual(
            extract_emails(text),
            ["ivan.petrov+billing@sub.example.ru", "anna@site.io"],
        )

    def test_uppercase_normalized_and_deduplicated(self):
        self.assertEqual(
            extract_emails("USER@Example.COM и ещё раз user@example.com"),
            ["user@example.com"],
        )

    def test_invalid_values_ignored(self):
        text = "нет почты: user@domain, @username, a@b.c, bad..dot@example.com, test@example.com-"
        self.assertEqual(extract_emails(text), [])

    def test_trailing_dot_not_included(self):
        self.assertEqual(extract_emails("Пишите: test@example.com."), ["test@example.com"])

    def test_cyrillic_address(self):
        self.assertEqual(extract_emails("Почта: Иван@Почта.РФ"), ["иван@почта.рф"])

    def test_zero_width_and_empty(self):
        self.assertEqual(extract_emails("test@example.com\u200b"), ["test@example.com"])
        self.assertEqual(extract_emails(""), [])
        self.assertEqual(extract_emails(None), [])

    def test_normalize_email(self):
        self.assertEqual(normalize_email("  Test@Example.COM "), "test@example.com")
        self.assertIsNone(normalize_email("not-an-email"))
        self.assertIsNone(normalize_email("a@@b.ru"))


if __name__ == "__main__":
    unittest.main()
