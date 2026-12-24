import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / ".claude/skills/challenge/routing.py"
SPEC = importlib.util.spec_from_file_location("challenge_routing", SCRIPT)
routing = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(routing)


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.on_path = ["codex", "claude"]  # not whatever this machine has installed
        which = patch.object(routing.shutil, "which", lambda name: name if name in self.on_path else None)
        which.start()
        self.addCleanup(which.stop)

    def test_routine_uses_claude_only_when_codex_is_missing(self):
        for on_path, expected in ((["claude"], "claude"), (["codex"], "codex"), ([], "codex")):
            self.on_path = on_path
            with self.subTest(on_path=on_path):
                self.assertEqual(routing.route("auto", "routine"), expected)
                self.assertEqual(routing.route("codex", "routine"), "codex")

    def test_confirm_lists_the_installed_reviewers(self):
        for on_path, expected in ((["codex", "claude"], "codex, claude"), (["claude"], "claude"), ([], "none")):
            self.on_path, stdout = on_path, io.StringIO()
            with self.subTest(on_path=on_path), patch("sys.stdout", stdout), patch(
                "sys.argv", ["routing.py", "auto", "--stakes", "consequential"]
            ):
                routing.main()
            self.assertEqual(stdout.getvalue(), f"confirm\ninstalled: {expected}\n")

    def test_routine_uses_one_codex_critic(self):
        self.assertEqual(routing.route("auto", "routine"), "codex")

    def test_consequential_waits_for_confirmation(self):
        self.assertEqual(routing.route("auto", "consequential"), "confirm")

    def test_explicit_choices_win_at_every_stakes_level(self):
        for critic in ("codex", "claude", "both", "measure"):
            for stakes in ("routine", "consequential", None):
                with self.subTest(critic=critic, stakes=stakes):
                    self.assertEqual(routing.route(critic, stakes), critic)

    def test_no_silent_default_when_stakes_are_unknown(self):
        with self.assertRaisesRegex(ValueError, "classify"):
            routing.route("auto")
