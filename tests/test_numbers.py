"""The quoted lines listed in check_numbers.py, and the counts in intervals.py, must match the saved runs."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import check_numbers  # noqa: E402
import intervals  # noqa: E402


class QuotedNumbers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.counts, cls.quoted = check_numbers.collect()  # regrades 96 saved builds, about 10 s

    def test_every_quoted_line_is_on_its_page(self):
        self.assertEqual(check_numbers.missing(self.quoted), [])

    def test_interval_counts_equal_the_saved_runs(self):
        self.assertEqual([(k, n) for _, k, n in intervals.COUNTS], self.counts)

    def test_a_changed_number_is_caught(self):
        page, text = self.quoted[0]
        self.assertEqual(check_numbers.missing([(page, text.replace("20", "21"))]), [(page, text.replace("20", "21"))])


if __name__ == "__main__":
    unittest.main()
