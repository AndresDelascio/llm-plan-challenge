# Changelog

Dates are when the work was committed. Each benchmark froze its rules in a commit before the first model call.

## 1.1.0 (2026-12-24)

- **Fix, format check:** an issue written in another style after the verdict or after a complete issue (`**1. [blocker] ...**`, `1. Blocker: ...`, `#### 2. ...`, a bold `Failure:` line) was dropped as a closing remark, so a review with a blocker could be saved as clear. A reply in one of these styles is now rejected. Any other closing text is still left out of the saved review, but the runner now prints it, because it can hold a concern. Every saved reply that passed before still passes with the same text.
- **Reviewer choice:** a routine plan goes to Claude when only Claude is installed, instead of ending in `NOT CHALLENGED`. For a high-stakes plan the skill offers only installed reviewers. A failed sign-in is reported and never retried with the other provider. The final report names the reviewer.
- **Plan size:** the 500-word and 4096-byte limit is now also stated for the revised plan, because the recheck sends it.
- **Runner errors:** when a CLI fails, the message ends with the CLI's own last error line, left out when it repeats the plan. Ctrl-C now also stops the CLI's child processes. A file name the Windows console cannot print no longer turns a saved review into an error.
- **Scoring:** `score.py blind` mixed up critiques when two run folders had the same name. None of the saved scores used such folders.
- **Regrading saved builds:** the time limit is 60 s instead of 10 s, so a busy machine cannot turn a pass into a failure, and a new failure names its task and symptom. Live runs keep 10 s.
- **README and results pages:** headline and missing-fact result now match the data and the frozen rule; shorter README.
- **Removed** the unused `docs/findings.svg`.
- **Fix, Claude reviewer on Windows:** the rubric was passed as a multi-line `--system-prompt` argument. When `claude` is a `.cmd` shim (an npm install), cmd.exe cut it at the first newline, so the reviewer got 241 of 604 characters and lost the format rules. The rubric now goes in a temporary file through `--system-prompt-file`. A test with a fake shim covers it. My benchmark machine resolves the native `claude.exe`, which is not a shim. One live review through that native install worked with the new flag (Claude Code 2.1.319, 2026-12-24); an npm install is still untested with a live call. I chose the flag because it fails loudly: the CLI exits with an error on a flag it does not know (checked on the same version), and the runner then stops with `NOT CHALLENGED` instead of reviewing without the rubric. **If you installed the skill or plugin before this change, install it again to get the fix.**

- **Correction, outcome test:** the grader bug had failed 21 correct first builds, not 19. The run files show 12, 5, 5 and 5 first-build passes as first recorded, and 12 in every arm after the regrade. The pages now say 21.
- **Limits:** the README now says that the blinding hides only file names, that the main grader's prompt and model were not saved, that the second grader changed prompt and context as well as model, that runs went in a fixed order, and that older follow-up, outcome and regrade rows have no time.
- **Timestamps:** new rows from the follow-up, outcome and regrade scripts carry a `utc` field. Rows recorded before this change have no time, and the reports read both.
- **Runner:** a timeout now also stops the CLI's child processes. On Windows the CLIs are `.cmd` shims, and a 2 s timeout used to return after 20 s because Node kept the output pipe open.
- **Outcome grader:** the model's code now runs with no environment variables, so it cannot read API keys.
- **Results:** exact 95% intervals for every pass count ([evals/intervals.py](evals/intervals.py)). 12 of 12 means at least 73.5%, not 100%.
- **Verified:** with the skill's flags, Codex's read-only sandbox refused a write on native Windows, both with shell on and with shell off ([runs/sandbox-check-windows](runs/sandbox-check-windows/)).
- **Stakes rule reworded** to catch indirect money risk (prices, stock, orders or pay set from the output). 16 of 16 with both models, including four held-out plans; rules frozen before the run.
- **Missing-fact outcome test:** the prompts leave out key facts. Plain chat that cannot ask passed 2 of 12 first builds; told it may ask, 12 of 12; a plan with a questions step 11; a reviewed plan 10. Per the frozen rule, the skill gets no questions step.
- **Second grader:** Codex regraded 30 extra findings blind and agreed with the Claude grader on 16. Each favoured its own family's findings, so the claim that Claude writes more valid extra findings is now marked as grader-dependent. A blind sheet for a person is in [runs/regrade](runs/regrade/).
- **Plugin:** the repository is now also a Claude Code plugin and marketplace (`.claude-plugin/`), checked with `claude plugin validate`.
- **CI:** tests run on Linux, Windows and macOS with Python 3.9 and 3.13, plus both dry runs.
- **CI:** also dry-runs the missing-fact suite.
- **Follow-up report:** reads its files as UTF-8 and closes them, so the result no longer depends on the Windows default encoding. Its output is unchanged.
- **README:** results first in three lines, the basis of each number in the results table, one real decision table, a folder map, and the five main limits ahead of the other ten. No number changed.

## 2026-11-20

- **Outcome test:** four ways to build six small functions, 12 runs each, judged by hidden tests. All 48 first builds passed. A grader bug that had failed 21 correct builds was fixed, and the saved replies were regraded. A second fix stops an answer from faking a pass.
- **Follow-up tests of the idea:** "make it better" against a review, a second read against a second model, and the stakes rule (10 of 12 for each model).

## 2026-11-19

- **Matched-pair benchmark:** 12 synthetic plans in six pairs, 48 reviewer calls, graded blind by an AI grader. Codex was faster and always returned a usable review. Claude wrote more extra findings that held up.
- **Codex at medium effort:** rerun to match Claude's effort. It took twice as long and found nothing more.
- **Skill:** risk-based routing (Codex by default, asks before using Claude on consequential plans), format check, `NOT CHALLENGED` on a failed review.
- **Pilot:** three of my real plans, 20 issues raised, all accepted. Seeded test with planted flaws.
- MIT license, README rewritten as a study, how-it-works visuals.
