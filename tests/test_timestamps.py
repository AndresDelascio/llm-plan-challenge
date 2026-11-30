"""New rows from the follow-up, outcome and regrade scripts carry a UTC time. No model is called."""

from datetime import datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals/plan-review"))
sys.path.insert(0, str(ROOT / "evals/outcome"))
import followup  # noqa: E402
import outcome  # noqa: E402
import regrade  # noqa: E402


def fake_review(provider, payload, instruction):
    return "valid: fine\n```python\ndef f():\n    pass\n```", {}, {}


class UtcOnNewRows(unittest.TestCase):
    def assertUtc(self, row):
        self.assertEqual(datetime.fromisoformat(row["utc"]).utcoffset().total_seconds(), 0)

    def test_followup_rows(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(followup.review, "review", fake_review):
            out = Path(tmp) / "run"
            with patch("sys.stdout"):
                followup.run([("a-revise-codex-1", "claude", "revise", "plan")], out)
            self.assertUtc(json.loads((out / "runs.jsonl").read_text(encoding="utf-8")))

    def test_outcome_runs(self):
        with patch.object(outcome.review, "review", fake_review):
            self.assertUtc(outcome.one_run("plain", "t1-gate"))

    def test_regrade_rows(self):
        item = regrade.sample()[0]
        with tempfile.TemporaryDirectory() as tmp, patch.object(regrade, "OUT", Path(tmp)), \
                patch.object(regrade.review, "review", fake_review), patch("sys.stdout"):
            regrade.regrade([item])
            row = json.loads((Path(tmp) / "codex.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(row["judgment"], "valid")
        self.assertUtc(row)


if __name__ == "__main__":
    unittest.main()
