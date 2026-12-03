import sys
import types
import unittest
from pathlib import Path

# Allows the pure helper tests to run in minimal environments before psycopg2 is installed.
try:
    import psycopg2  # noqa: F401
except ModuleNotFoundError:
    sys.modules["psycopg2"] = types.ModuleType("psycopg2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capture_address_video as task5  # noqa: E402


class FakeCursor:
    description = [("Id",), ("Name",)]

    def __init__(self):
        self.query = ""
        self.params = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params):
        self.query = query
        self.params = params

    def fetchall(self):
        return []


class FakeConnection:
    def __init__(self):
        self.cursor_instance = FakeCursor()

    def cursor(self):
        return self.cursor_instance


class Task5LogicTests(unittest.TestCase):
    def test_address_complete(self):
        self.assertTrue(task5.complete({
            "postcode": "12345", "city": "Berlin",
            "street": "Main Street", "house_no": "1",
        }))

    def test_address_incomplete_when_value_is_blank(self):
        self.assertFalse(task5.complete({
            "postcode": "12345", "city": "Berlin",
            "street": " ", "house_no": "1",
        }))

    def test_address_normalization(self):
        self.assertEqual(
            task5.normalize_address_value("  Main   STREET  "),
            "main street",
        )

    def test_company_query_skips_existing_nonempty_video_urls(self):
        conn = FakeConnection()
        self.assertEqual(task5.fetch_companies(conn, None, 2), [])
        self.assertIn("NOT EXISTS", conn.cursor_instance.query)
        self.assertIn('"VideoUrl"', conn.cursor_instance.query)
        self.assertEqual(conn.cursor_instance.params, [False, None, None, 2])


if __name__ == "__main__":
    unittest.main()
