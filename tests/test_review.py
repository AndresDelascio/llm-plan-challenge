import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".claude/skills/challenge/review.py"
SPEC = importlib.util.spec_from_file_location("challenge_review", SCRIPT)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)

CLEAR = "VERDICT: NO BLOCKING ISSUES"
BLOCKED = """VERDICT: BLOCKED
### 1. [blocker] Data lost
- Failure: Restart drops the attendance history.
- Fix: Persist entries before reporting success."""


def codex_result(answer, *extra):
    events = [
        {"type": "thread.started", "thread_id": "test"},
        *extra,
        {"type": "item.completed", "item": {"type": "agent_message", "text": answer}},
        {"type": "turn.completed", "usage": {"input_tokens": 400, "cached_input_tokens": 200, "output_tokens": 28}},
    ]
    return "\n".join(map(json.dumps, events))


def claude_result(answer, **overrides):
    result = {
        "type": "result", "subtype": "success", "result": answer, "is_error": False, "num_turns": 1,
        "usage": {"input_tokens": 240, "output_tokens": 27, "cache_read_input_tokens": 80},
    }
    return json.dumps(result | overrides)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="challenge tests ")
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name)
        self.plan = self.project / "draft.md"
        self.plan.write_text("## Goal\nSave attendance.\n## Plan\nStore entries in memory.", encoding="utf-8")
        self.report = self.project / "critique.md"
        self.metrics = self.project / "critique.usage.json"

    def run_review(self, provider, stdout, *, returncode=0, stderr=""):
        observed = {}

        def invoke(command, **kwargs):
            observed.update(command=command, **kwargs)
            cwd = Path(kwargs["cwd"])
            self.assertTrue(cwd.is_dir())
            self.assertEqual(list(cwd.iterdir()), [])
            self.assertNotEqual(cwd, self.project)
            return subprocess.CompletedProcess(command, returncode, stdout, stderr)

        with patch.object(runner.shutil, "which", return_value=f"/test/{provider}"), patch.object(
            runner, "run_limited", side_effect=invoke
        ):
            runner.save_review(provider, self.plan, self.report)
        return observed

    def test_codex_blocker_and_usage(self):
        call = self.run_review("codex", codex_result(BLOCKED))
        self.assertIn("--ignore-user-config", call["command"])
        self.assertIn("read-only", call["command"])
        self.assertIn("features.shell_tool=false", call["command"])
        self.assertIn('model_reasoning_effort="low"', call["command"])
        self.assertEqual(call["command"][-1], "-")
        self.assertEqual(call["input"].split("=== PLAN ===\n", 1)[1], self.plan.read_text(encoding="utf-8"))
        self.assertEqual(self.report.read_text(encoding="utf-8"), BLOCKED + "\n")
        self.assertEqual(json.loads(self.metrics.read_text(encoding="utf-8"))["usage"]["cached_input_tokens"], 200)

    def test_claude_fresh_process_and_usage(self):
        with patch.dict(runner.os.environ, {"CLAUDECODE": "1"}):
            call = self.run_review("claude", claude_result(CLEAR))
        command = call["command"]
        self.assertNotIn("CLAUDECODE", call["env"])
        self.assertIn("--safe-mode", command)
        self.assertIn("--strict-mcp-config", command)
        self.assertEqual(command[command.index("--tools") + 1], "")
        self.assertEqual(command[command.index("--effort") + 1], "medium")
        self.assertEqual(call["input"], "=== PLAN ===\n" + self.plan.read_text(encoding="utf-8"))
        self.assertEqual(self.report.read_text(encoding="utf-8"), CLEAR + "\n")
        self.assertEqual(json.loads(self.metrics.read_text(encoding="utf-8"))["usage"]["cache_read_input_tokens"], 80)

    def test_claude_resolved_model_and_cost_are_recorded(self):
        self.run_review("claude", claude_result(CLEAR, modelUsage={"claude-test-1": {}}, total_cost_usd=0.0123))
        saved = json.loads(self.metrics.read_text(encoding="utf-8"))
        self.assertEqual((saved["resolved_models"], saved["reported_cost_usd"]), (["claude-test-1"], 0.0123))

    def test_rejects_codex_tool_event(self):
        event = {"type": "item.completed", "item": {"type": "command_execution"}}
        with self.assertRaisesRegex(runner.ReviewError, "used a tool"):
            self.run_review("codex", codex_result(CLEAR, event))
        self.assertFalse(self.report.exists())
        self.assertFalse(self.metrics.exists())

    def test_rejects_truncated_codex_stream(self):
        stdout = '\n'.join(codex_result(CLEAR).splitlines()[:-1])
        with self.assertRaisesRegex(runner.ReviewError, "no completed critique"):
            self.run_review("codex", stdout)
        self.assertFalse(self.report.exists())
        self.assertFalse(self.metrics.exists())

    def test_rejects_claude_failure_and_extra_turn(self):
        for override in ({"is_error": True}, {"num_turns": 2}):
            with self.subTest(override=override), self.assertRaises(runner.ReviewError):
                self.run_review("claude", claude_result(CLEAR, **override))
        self.assertFalse(self.report.exists())
        self.assertFalse(self.metrics.exists())

    def test_rejects_malformed_and_inconsistent_critique(self):
        for answer in ("", "VERDICT: BLOCKED", BLOCKED.replace("### 1.", "### 3.")):
            with self.subTest(answer=answer), self.assertRaises(runner.ReviewError):
                runner.validate(answer)

    def test_slightly_long_review_passes_and_rejected_reply_is_kept(self):
        long = BLOCKED.replace("history.", "history. " + "word " * 250)  # about 270 words, as Claude returned live
        self.assertGreater(len(long.split()), 250)
        runner.validate(long)
        with self.assertRaises(runner.ReviewError):
            runner.validate(BLOCKED.replace("history.", "history. " + "word " * 400))
        with self.assertRaises(runner.ReviewError):
            self.run_review("claude", claude_result("VERDICT: BLOCKED"))
        self.assertFalse(self.report.exists())
        self.assertFalse(self.metrics.exists())
        self.assertEqual((self.project / "critique.rejected.txt").read_text(encoding="utf-8"), "VERDICT: BLOCKED")

    def test_closing_remark_is_dropped_but_a_later_issue_is_not(self):
        self.assertEqual(runner.validate(CLEAR + "\n\nThe plan is sound."), CLEAR + "\n")
        self.assertEqual(runner.validate(BLOCKED + "\n\nSteps 3 and 4 are fine."), BLOCKED + "\n")
        with self.assertRaises(runner.ReviewError):
            runner.validate(BLOCKED + "\nA remark.\n### 2. [minor] Lost\n- Failure: x\n- Fix: y")

    def test_an_issue_in_another_style_is_not_dropped_as_a_remark(self):
        minor = BLOCKED.replace("BLOCKED", "PROCEED WITH CHANGES").replace("[blocker]", "[minor]")
        hidden = (
            "**1. [blocker] Data lost**", "## 1. [blocker] Data lost", "#### 2. [Blocker] Data lost",
            "2. **[ MAJOR ]** Data lost", "- \\[minor\\] Data lost", "A remark.\n1) [blocker] Data lost",
            "**2. Data lost**\n- **Failure:** Restart drops it.", "2. Data lost\n* __fix__ : Persist it.",
            "**1. Blocker: data lost**", "1. (blocker) Data lost", "**Major** - Data lost", "**Failure** \u2013 Data lost",
            "**Severity: blocker** Data lost",
        )
        for start in (CLEAR, minor):
            for text in hidden:
                with self.subTest(start=start[:20], text=text), self.assertRaisesRegex(runner.ReviewError, "issue count"):
                    runner.validate(start + "\n" + text)
        remark = "\n\n**Note:** the fix in step 3 prevents a failure, so I found no blocker [see step 3]."
        self.assertEqual(runner.validate(CLEAR + remark), CLEAR + "\n")
        self.assertEqual(runner.validate(CLEAR + "\nMinor wording aside, the plan is ready."), CLEAR + "\n")

    def test_cli_failure_shows_its_last_error_line(self):
        cases = (
            ("", "starting\nerror: unexpected argument '--safe-mode' found\n\n", "error: unexpected argument '--safe-mode' found"),
            ("npm warning\nunknown option", "", "unknown option"),
            ("", "e" * 300, "e" * 200 + "..."),
        )
        for stdout, stderr, detail in cases:
            with self.subTest(detail=detail[:30]), self.assertRaises(runner.ReviewError) as caught:
                self.run_review("claude", stdout, returncode=2, stderr=stderr)
            self.assertEqual(str(caught.exception), f"claude exited with code 2; check CLI setup and connectivity: {detail}")

    def test_cli_failure_does_not_repeat_json_or_the_plan(self):
        cases = (
            ('{"type": "error"}', ""), ('{\n  "type": "error"\n}', ""), ("", ""),
            ("", "bad input: 'STORE entries in memory.'"), ("", "Save attendance."),
        )
        for stdout, stderr in cases:
            with self.subTest(stdout=stdout, stderr=stderr), self.assertRaisesRegex(runner.ReviewError, "connectivity$"):
                self.run_review("codex", stdout, returncode=1, stderr=stderr)

    def test_a_path_the_console_cannot_encode_still_succeeds(self):
        stdout = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        output = self.project / "критика.md"
        with patch("sys.argv", ["review.py", "codex", str(self.plan), str(output)]), patch("sys.stdout", stdout), patch.object(
            runner, "review", return_value=(CLEAR, {}, {})
        ):
            runner.main()
        stdout.flush()
        self.assertTrue(output.exists())
        self.assertIn(b"Saved ", stdout.buffer.getvalue())

    def test_a_dropped_remark_is_printed(self):
        remark = "However, step 3 deletes the only backup."
        for answer, shown in ((CLEAR + "\r\n\r\n" + remark, True), (CLEAR + "\n", False), (BLOCKED, False)):
            with self.subTest(answer=answer), patch("sys.stderr", io.StringIO()) as stderr, patch.object(
                runner, "review", return_value=(answer, {}, {})
            ):
                runner.save_review("codex", self.plan, self.project / f"r{len(answer)}.md")
                self.assertEqual(remark in stderr.getvalue(), shown)
                self.assertEqual(bool(stderr.getvalue()), shown)

    def test_login_failure_preserves_plan_and_hides_raw_output(self):
        plan_before = self.plan.read_bytes()
        with self.assertRaisesRegex(runner.ReviewError, "^claude requires sign-in$"):
            self.run_review("claude", "Not logged in · internal diagnostics", returncode=1)
        self.assertEqual(self.plan.read_bytes(), plan_before)
        self.assertFalse(self.report.exists())
        self.assertFalse(self.metrics.exists())

    def test_missing_cli_returns_actionable_message(self):
        with patch.object(runner.shutil, "which", return_value=None):
            with self.assertRaisesRegex(runner.ReviewError, "codex CLI not found on PATH"):
                runner.save_review("codex", self.plan, self.report)
        self.assertFalse(self.report.exists())

    def test_timeout_exits_without_artifacts(self):
        error = subprocess.TimeoutExpired("codex", runner.TIMEOUT)
        args = ["review.py", "codex", str(self.plan), str(self.report)]
        stderr = io.StringIO()
        with patch("sys.argv", args), patch("sys.stderr", stderr), patch.object(
            runner, "run_limited", side_effect=error
        ), patch.object(runner.shutil, "which", return_value="codex"):
            with self.assertRaises(SystemExit) as exit_info:
                runner.main()
        self.assertEqual(exit_info.exception.code, 1)
        self.assertIn("NOT CHALLENGED: codex timed out", stderr.getvalue())
        self.assertFalse(self.report.exists())
        self.assertFalse(self.metrics.exists())

    def test_timeout_also_stops_a_grandchild_that_holds_the_pipe(self):
        # The Windows .cmd shim case on any OS: the child exits only when killed, and its own
        # child keeps the output pipe open. Plain subprocess.run waited the full 30 s here.
        import sys
        from time import monotonic
        grandchild = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); time.sleep(30)"
        started = monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            runner.run_limited([sys.executable, "-c", grandchild], input="", cwd=None, env=None, timeout=2)
        self.assertLess(monotonic() - started, 15)

    def test_ctrl_c_stops_the_child(self):
        wait, started = subprocess.Popen.communicate, []

        def interrupted(process, *args, **kwargs):
            if started:
                return wait(process, *args, **kwargs)
            started.append(process)
            self.addCleanup(wait, process)
            self.addCleanup(process.kill)
            raise KeyboardInterrupt

        with patch.object(subprocess.Popen, "communicate", interrupted), self.assertRaises(KeyboardInterrupt):
            runner.run_limited([sys.executable, "-c", "import time; time.sleep(30)"], input="", cwd=None, env=None, timeout=60)
        self.assertIsNotNone(started[0].poll())

    def test_full_rubric_reaches_claude_through_a_shell_shim(self):
        # A fake `claude` behind a real shim (.cmd on Windows, sh elsewhere) records the system
        # prompt it ends up with. On Windows, cmd.exe cuts a multi-line argument at the first newline.
        import os
        import sys
        fake = self.project / "fake_claude.py"
        seen = self.project / "seen.json"
        fake.write_text(
            "import json, sys\n"
            "a = sys.argv[1:]\n"
            "if '--system-prompt-file' in a:\n"
            "    prompt = open(a[a.index('--system-prompt-file') + 1], 'rb').read().decode('utf-8')\n"
            "else:\n"
            "    prompt = a[a.index('--system-prompt') + 1]\n"
            f"json.dump({{'prompt': prompt, 'stdin': sys.stdin.buffer.read().decode('utf-8')}}, open({str(seen)!r}, 'w'))\n"
            f"print({claude_result(CLEAR)!r})\n", encoding="utf-8")
        if os.name == "nt":
            shim = self.project / "claude.cmd"
            shim.write_text(f'@echo off\n"{sys.executable}" "{fake}" %*\n', encoding="utf-8")
        else:
            shim = self.project / "claude"
            shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake}" "$@"\n', encoding="utf-8")
            shim.chmod(0o755)
        rubric = runner.RUBRIC.read_text(encoding="utf-8").strip()
        self.assertIn("\n", rubric)
        with patch.object(runner.shutil, "which", return_value=str(shim)):
            answer, _, _ = runner.review("claude", "Goal: x\n1. step", rubric)
        self.assertEqual(answer, CLEAR)
        got = json.loads(seen.read_text(encoding="utf-8"))
        self.assertEqual(got["prompt"], rubric)
        self.assertEqual(got["stdin"].replace("\r\n", "\n"), "=== PLAN ===\nGoal: x\n1. step")

    @unittest.skipUnless(os.name == "nt", "cmd.exe shims exist only on Windows")
    def test_codex_plan_and_quoted_settings_survive_a_cmd_shim(self):
        fake = self.project / "fake_codex.py"
        seen = self.project / "seen.json"
        fake.write_text(
            "import json, sys\n"
            f"json.dump([sys.argv[1:], sys.stdin.buffer.read().decode('utf-8')], open({str(seen)!r}, 'w'))\n"
            f"print({codex_result(CLEAR)!r})\n", encoding="utf-8")
        shim = self.project / "codex.cmd"
        shim.write_text(f'@echo off\n"{sys.executable}" "{fake}" %*\n', encoding="utf-8")
        plan = "Goal: café 20 °C → 日本 🎯\n1. 100% & done"
        with patch.object(runner.shutil, "which", return_value=str(shim)):
            answer, _, _ = runner.review("codex", plan, "Rubric.")
        self.assertEqual(answer, CLEAR)
        args, stdin = json.loads(seen.read_text(encoding="utf-8"))
        self.assertEqual([args[i + 1] for i, arg in enumerate(args) if arg == "-c"], [
            'approval_policy="never"', 'model_reasoning_effort="low"', "features.shell_tool=false", 'web_search="disabled"'])
        self.assertEqual(stdin.replace("\r\n", "\n"), "Rubric.\n\n=== PLAN ===\n" + plan)

    def test_input_limits_and_collision_stop_before_cli_call(self):
        for text in ("", "word " * 501, "é" * 2049):
            self.plan.write_text(text, encoding="utf-8")
            with patch.object(runner, "review") as invoke, self.assertRaises(runner.ReviewError):
                runner.save_review("codex", self.plan, self.report)
            invoke.assert_not_called()
        self.report.write_text("existing", encoding="utf-8")
        with patch.object(runner, "review") as invoke, self.assertRaisesRegex(runner.ReviewError, "already exists"):
            runner.save_review("codex", self.plan, self.report)
        invoke.assert_not_called()
        self.assertEqual(self.report.read_text(encoding="utf-8"), "existing")

    def test_seeded_plan_paths_fit_default_budget(self):
        for path in sorted((ROOT / "challenge/seeded-test").glob("plan-?.md")):
            with self.subTest(path=path):
                self.assertLessEqual(path.stat().st_size, 4096)
                self.assertLessEqual(len(path.read_text(encoding="utf-8").split()), 500)
