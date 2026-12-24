"""Run and validate one independent plan critique (Python 3.9+)."""

import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from time import monotonic


TIMEOUT = 180
# The rubric asks for 250 words. Models do not count words exactly (Claude returned 270 on a
# well-formed review), so the hard limit leaves slack. The 4096-byte cap still bounds the size.
MAX_WORDS = 400
RUBRIC = Path(__file__).with_name("critic-prompt.md")
DEFAULT_EFFORT = {"codex": "low", "claude": "medium"}
VERDICTS = {
    "BLOCKED": "blocker",
    "PROCEED WITH CHANGES": "changes",
    "NO BLOCKING ISSUES": "clear",
}
# An issue in another style: "**2. [Blocker] Data lost**", "1. Blocker: ...", "**Failure** - ..." or "- Fix: ...".
ISSUE_TAG = re.compile(r"\[[\W_]*(blocker|major|minor)[\W_]*\]", re.I)
ISSUE_LINE = re.compile(r"[\W\d_]*(failure|fix|blocker|major|minor|severity)[\W_]*[:)\u2013\u2014-]", re.I)


class ReviewError(Exception):
    pass


def run_limited(command, *, input, cwd, env, timeout):
    """subprocess.run that also stops grandchildren on a timeout, Ctrl-C or any other error. On
    Windows the CLIs are .cmd shims: subprocess.run kills only the shim, and then waits for Node,
    which still holds the output pipe (measured: a 2 s timeout returned after 20 s). On Linux and
    macOS the child has its own session, so Ctrl-C in the terminal does not reach it."""
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", errors="replace", cwd=cwd, env=env, start_new_session=os.name != "nt",
    )
    try:
        stdout, stderr = process.communicate(input, timeout=timeout)
    except BaseException:  # Ctrl-C is not an Exception
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
        else:
            with contextlib.suppress(ProcessLookupError, PermissionError):  # already gone (macOS: EPERM)
                os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def validate(text):
    # Claude sometimes adds a closing remark after the required format (3 of 24 benchmark runs).
    # Drop it and keep the review. Text that looks like another issue is still rejected; save_review
    # prints whatever is dropped, because a style not listed above can still get here.
    kept, count = [], 0
    rest = iter(text.splitlines())
    for line in rest:
        if line.strip():
            if count % 3 == 1 and not line.strip().startswith("### "):
                if any(extra.strip().startswith("### ") or ISSUE_TAG.search(extra) or ISSUE_LINE.match(extra)
                       for extra in (line, *rest)):
                    raise ReviewError("invalid issue count or format")
                break
            count += 1
        kept.append(line)
    text = "\n".join(kept)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    verdict = lines[0].removeprefix("VERDICT: ") if lines and lines[0].startswith("VERDICT: ") else ""
    if verdict not in VERDICTS or len(text.split()) > MAX_WORDS or len(text.encode("utf-8")) > 4096:
        raise ReviewError("invalid or oversized critique")
    body = lines[1:]
    if len(body) % 3 or len(body) > 15:
        raise ReviewError("invalid issue count or format")
    severities = []
    for index in range(0, len(body), 3):
        heading, failure, fix = body[index:index + 3]
        number = index // 3 + 1
        match = re.fullmatch(rf"### {number}\. \[(blocker|major|minor)\] \S.*", heading)
        if not match or not re.fullmatch(r"- Failure: \S.*", failure) or not re.fullmatch(r"- Fix: \S.*", fix):
            raise ReviewError(f"invalid format for issue {number}")
        severities.append(match[1])
    expected = "clear"
    if severities:
        expected = "blocker" if "blocker" in severities else "changes"
    if VERDICTS[verdict] != expected:
        raise ReviewError("verdict disagrees with issue severities")
    return text.strip() + "\n"


def parse_codex(stdout):
    answer = None
    usage = None
    for line in stdout.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        kind = event["type"]
        if kind in {"turn.failed", "error"}:
            raise ReviewError("Codex reported a failed run")
        if kind == "item.completed":
            item = event["item"]
            if item["type"] == "agent_message":
                answer = item["text"]
            elif item["type"] != "reasoning":
                raise ReviewError("Codex used a tool or returned an unexpected item")
        if kind == "turn.completed":
            usage = event.get("usage")
    if not isinstance(answer, str) or usage is None:
        raise ReviewError("Codex returned no completed critique or usage")
    return answer, usage, {}


def parse_claude(stdout):
    response = json.loads(stdout)
    if response["type"] != "result" or response["subtype"] != "success" or response["is_error"]:
        raise ReviewError("Claude reported a failed run")
    if response["num_turns"] != 1 or not isinstance(response.get("result"), str):
        raise ReviewError("Claude returned no single-turn critique")
    # Claude reports the model it resolved and a dollar cost; Codex reports neither.
    extra = {"resolved_models": sorted(response.get("modelUsage") or {}), "reported_cost_usd": response.get("total_cost_usd")}
    return response["result"], response.get("usage"), extra


def failure_detail(stdout, stderr, plan):
    """The CLI's own last error line, or "" when it could repeat the plan: error messages get logged."""
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    if not lines and not re.search(r"^\s*\[?\s*\{", stdout, re.M):  # JSON output is not a message
        lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if not lines:
        return ""
    word = re.compile(r"[^\W_]+")  # outside the f-string: a backslash inside one needs Python 3.12
    detail, source = (f" {' '.join(word.findall(text.lower()))} " for text in (lines[-1], plan))
    for text, other in ((detail, source), (source, detail)):
        words = text.split()  # a run of four shared words, or all of a shorter text, counts as a repeat
        if any(f" {' '.join(words[i:i + 4])} " in other for i in range(max(1, len(words) - 3))):
            return ""
    return lines[-1] if len(lines[-1]) <= 200 else lines[-1][:200] + "..."


def review(provider, plan, rubric, model=None, effort=None):
    executable = shutil.which(provider)
    if not executable:
        raise ReviewError(f"{provider} CLI not found on PATH")
    effort = effort or DEFAULT_EFFORT[provider]
    model_flags = ["--model", model] if model else []
    if provider == "codex":
        flags = [
            "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config",
            "--ignore-rules", "-s", "read-only", "-c", "approval_policy=\"never\"",
            "-c", f'model_reasoning_effort="{effort}"', "-c", "features.shell_tool=false",
            "-c", "web_search=\"disabled\"", *model_flags, "-",
        ]
        parser = parse_codex
        stdin = rubric + "\n\n=== PLAN ===\n" + plan
    else:
        flags = [
            "-p", "--safe-mode", "--tools", "", "--strict-mcp-config", "--effort", effort,
            "--max-turns", "1", "--no-session-persistence", "--output-format", "json",
            *model_flags,
        ]
        parser = parse_claude
        stdin = "=== PLAN ===\n" + plan

    env = os.environ.copy()
    if provider == "claude":
        env.pop("CLAUDECODE", None)  # Start a fresh process even when the writer is Claude.
    with tempfile.TemporaryDirectory(prefix="plan-challenge-") as scratch:
        cwd = Path(scratch, "cwd")  # stays empty, so the reviewer has nothing to read
        cwd.mkdir()
        if provider == "claude":
            # The rubric goes in a file, not in an argument. Through a Windows .cmd shim, cmd.exe
            # cuts an argument at its first newline (measured: 604 characters sent, 241 received),
            # so the reviewer lost the format rules without any error.
            prompt_file = Path(scratch, "system-prompt.md")
            prompt_file.write_bytes(rubric.encode("utf-8"))  # bytes: no newline translation
            flags += ["--system-prompt-file", str(prompt_file)]
        result = run_limited([executable, *flags], input=stdin, cwd=cwd, env=env, timeout=TIMEOUT)
    if result.returncode:
        details = (result.stdout + result.stderr).lower()
        if any(hint in details for hint in ("not logged in", "please run /login", "unauthorized", "401 unauthorized")):
            raise ReviewError(f"{provider} requires sign-in")
        detail = failure_detail(result.stdout, result.stderr, plan)
        raise ReviewError(f"{provider} exited with code {result.returncode}; check CLI setup and connectivity"
                          + (f": {detail}" if detail else ""))
    try:
        answer, usage, extra = parser(result.stdout)
    except (ValueError, TypeError, KeyError) as error:
        raise ReviewError(f"{provider} returned unexpected JSON") from error
    return answer, usage, extra


def save_review(provider, plan_path, output, *, model=None, effort=None):
    usage_path = output.with_suffix(".usage.json")
    if output.exists() or usage_path.exists():
        raise ReviewError("output already exists; choose a new filename")
    if not output.parent.is_dir():
        raise ReviewError("output directory does not exist")
    if plan_path.stat().st_size > 4096:
        raise ReviewError("plan exceeds 4096 bytes")
    plan = plan_path.read_text(encoding="utf-8-sig").strip()
    if not plan or len(plan.split()) > 500:
        raise ReviewError("plan must have 1–500 words")
    effort = effort or DEFAULT_EFFORT[provider]
    started = monotonic()
    answer, usage, extra = review(provider, plan, RUBRIC.read_text(encoding="utf-8").strip(), model, effort)
    try:
        critique = validate(answer)
    except ReviewError:
        # Keep the rejected reply for diagnosis under a name the workflow never reads as a critique.
        output.with_suffix(".rejected.txt").write_text(answer, encoding="utf-8")
        raise
    metadata = {
        "provider": provider,
        "requested_model": model,
        "requested_effort": effort,
        "wall_ms": round(1000 * (monotonic() - started)),
        "usage": usage,
        **extra,
    }
    with usage_path.open("x", encoding="utf-8") as sidecar:
        json.dump(metadata, sidecar, indent=2)
        sidecar.write("\n")
    try:
        with output.open("x", encoding="utf-8") as report:
            report.write(critique)
    except OSError:
        usage_path.unlink()
        raise
    # A remark can still hold a concern in plain prose, so show what validate() dropped.
    dropped = "\n".join(answer.splitlines()).strip()[len(critique.strip()):].strip()
    if dropped:
        print(f"Not saved, text after the review: {dropped}", file=sys.stderr)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("critic", choices=("codex", "claude"))
    cli.add_argument("plan", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--model", help="Optional model ID; omit for the CLI default")
    cli.add_argument("--effort", choices=("low", "medium", "high"))
    args = cli.parse_args()
    try:
        save_review(args.critic, args.plan, args.output, model=args.model, effort=args.effort)
    except subprocess.TimeoutExpired:
        cli.exit(1, f"NOT CHALLENGED: {args.critic} timed out after {TIMEOUT}s\n")
    except (ReviewError, OSError, UnicodeError) as error:
        cli.exit(1, f"NOT CHALLENGED: {error}\n")
    # A Windows pipe uses the ANSI code page. The critique is saved, so a path it cannot encode must not fail the run.
    encoding = sys.stdout.encoding or "utf-8"
    print(f"Saved {args.output}".encode(encoding, "backslashreplace").decode(encoding))


if __name__ == "__main__":
    main()
