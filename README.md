# Plan Challenge

**Does a plan get better when a second AI reviews it before anything is built?** A small measured study, and the tool I built for it.

I am Andres Delascio, a mechanical engineering graduate. I set the question, the rules and the tests, and I directed AI tools (Claude Code and ChatGPT) that wrote most of the code. [How this was built](#how-this-was-built)

## In one minute

AI coding assistants write confident plans, and I suspected they go easy on their own work (I did not test that). So `/challenge` hands the draft to a fresh AI reviewer, Codex or Claude, that sees only the plan and a checklist. Every issue it raises is accepted or rejected in a log, and the plan is revised before any code is written.

![The idea in five steps: you ask, Claude drafts a plan, a fresh reviewer reads only the plan, each issue is accepted or rejected, the plan is revised. Below, three measured answers: 20 issues raised on three real plans, which I judged myself and agreed with; no gain on small coding tasks; and asking did as well as planning when a fact was missing.](docs/overview.svg)

**Short answer:** On my own plans it raised 20 issues I agreed with. In controlled tests it did no better than simpler prompts.

- **My real plans.** Each of three project plans got four reviews, two from Codex and two from Claude. Together they raised 20 distinct issues and I accepted all 20 before writing any code. I was the only judge, and Claude wrote the plans and merged the duplicate issues. These runs used an earlier setup of the Claude reviewer. On one plan I first accepted 2 of 7 because I read the question as "pick one", then corrected it to all 7 the same day, after the reviewer names had been shown ([pilot](docs/benchmarks.md)).
- **Plans with flaws planted on purpose.** A plain "make this plan better" fixed as many of them as the review did.
- **Small coding tasks.** Skip the plan. When the prompt left out a fact, chat that was told it may ask did as well as planning, for fewer tokens.

**Limits:** a small study with made-up test plans, and no person has checked the AI grading yet. See [what this does not show](#what-this-does-not-show).

**How I kept it honest:** the plans, answer key and scoring rules were committed before the first model call, no failed call was rerun, and the results that go against the tool are reported like the others.

**Go deeper:** [full results](docs/portfolio-results.md) · [raw runs](runs/) · [a real decision log](#a-real-example) · [number checker](evals/check_numbers.py)

## When to use it

![A decision flow: if you can check the result in a minute and undo it easily, use plain chat with "ask me if a fact is missing"; otherwise plan it and run /challenge, which sends a routine plan to Codex, or to Claude when only Claude is installed, and asks you first when the stakes are high](docs/when-to-use.svg)

- **Just chat:** "Write `gate_time_s(start_tick, stop_tick)` for a 16-bit timer at 10,000 ticks per second." Plain chat got it right in about 9 seconds and under 1,500 tokens.
- **Plan and challenge:** "Plan how to swap the camera on my shot tracker without redoing the calibration." A wrong plan there is found only after hours of work. A purchase, a data migration or a public release is the same.

## Install

You need Python 3.9+ and at least one of these, signed in: [Codex CLI](https://developers.openai.com/codex/cli) (run `codex login`) or [Claude Code](https://code.claude.com/docs/en/quickstart). There is nothing else to install.

**To try it:** clone this repository and open Claude Code or Codex in its folder.

**For all your projects, in Claude Code** (2.1.292 or later): run this, start a new session and call it as `/challenge:challenge <idea>`.

```powershell
claude plugin install challenge --marketplace AndresDelascio/llm-plan-challenge
```

**By hand:** copy the whole [`.claude/skills/challenge/`](.claude/skills/challenge/) folder to one of these places, then start a new session.

| Client | One project | All your projects |
| --- | --- | --- |
| Claude Code | `.claude/skills/challenge/` | `~/.claude/skills/challenge/` |
| Codex | `.agents/skills/challenge/` | `~/.agents/skills/challenge/` |

The `SKILL.md` already in this repo's `.agents/skills/challenge/` is only a pointer and works only inside a clone, so do not copy that one.

**Not yet verified:** the Claude reviewer on Windows when `claude` is installed through npm. The fix for that case ([changelog](CHANGELOG.md)) passes a test with a fake CLI and one live review through the native `claude.exe`, but not yet a live review through npm.

## Use it

| Goal | Claude Code chat | Codex chat |
| --- | --- | --- |
| Let the skill pick the reviewer, or ask | `/challenge Plan a weekly attendance log` | `$challenge Plan a weekly attendance log` |
| Choose the reviewer | `/challenge claude <idea>` or `codex` | `$challenge claude <idea>` or `codex` |
| Get two separate opinions | `/challenge both <idea>` | `$challenge both <idea>` |
| Compare reviewers, two runs each | `/challenge measure <idea>` | `$challenge measure <idea>` |

Instead of an idea you can give the path of a Markdown plan, or nothing to use the current discussion.

- **Who reviews.** A routine plan goes to Codex, or to Claude when only Claude is installed. If a mistake would be expensive (money, safety, a public release, hard to undo), it asks you first and offers only the reviewers you have. A reviewer you name is always used, and the final report names the one that ran.
- **Privacy.** The plan text leaves your computer: to OpenAI when Codex reviews, to Anthropic when Claude does. With Codex installed, a routine plan goes to OpenAI without asking. Take secrets out first, or name `claude`.
- **Cost.** By default one reviewer call, plus one recheck if the review found a blocker.
- **When it fails.** If the reviewer times out or breaks the reply format, the plan is marked `NOT CHALLENGED` and any raw reply is kept. A failed sign-in is reported, and the plan is never sent to the other provider instead. It never makes up a review.

The full run is drawn in [nine steps](docs/how-it-works-run.png) and in a [two-page PDF](docs/how-it-works.pdf).

## A real example

I ran it on my plan to test my soccer shot analyzer from a new camera position. [The folder it left behind](challenge/shot-tracker-new-camera/) holds the first draft (`plan-v1.md`), the four reviews, the decisions (`decisions.md`) and the revised `plan.md`.

This is the decision table from [decisions.md](challenge/shot-tracker-new-camera/decisions.md), copied unedited. An "x" marks who raised the issue. Both Codex runs raised nothing on this plan. I judged the six issues shuffled, with no reviewer names, and gave no written reasons.

| # | Issue | Severity | Codex run 1 | Codex run 2 | Claude run 1 | Claude run 2 | Decision |
|---|-------|----------|:-:|:-:|:-:|:-:|----------|
| 1 | Pass line does not say which run it judges (engine off or on) or what the percentages are out of | major | | | x (#1) | x (#2, #5) | **Accept** |
| 2 | No rule on ball-click retries, reruns or dropped shots | major | | | x (#2) | x (#1) | **Accept** |
| 3 | Outcome mix (goals, misses, woodwork) has no minimum counts | major | | | x (#3) | x (#3) | **Accept** |
| 4 | No "inconclusive" result: 60 shots cannot separate pass from fail near the line | major | | | x (#4) | | **Accept** |
| 5 | Location not pinned to the benchmark goal, so a fail could not be blamed on camera position | minor | | | x (#5) | | **Accept** |
| 6 | All sessions share one tripod setup, so one bad or lucky setup decides the result | major | | | | x (#4) | **Accept** |

## What I found

**How to read these.** A *planted blocker* is a flaw put into a test plan on purpose, serious enough to stop the project. Times, tokens and hidden tests are measured. Whether a review finding is right was judged by an AI grader (Claude) that did not see the reviewer names. Tokens are the units of text an AI reads and writes, as each tool reports them.

- **Which reviewer is better?** A tie on the main measure. Both found all 18 planted blockers in every completed review, so the test was too easy to separate them. Codex took 7.1 s per review and always returned a usable reply. Claude took 17.9 s and 3 of its 24 replies broke the required format (24 of 24 passed in a later rerun, after I loosened the format check). On my real plans Claude raised 18 of the 20 issues and Codex 6.
- **Does the review beat a plain "make this plan better"?** No. That prompt fixed 24 of 24 planted flaws, the same as the review. It also made plans much longer (472 and 381 words against 183 and 212 median). The review keeps the plan short and leaves a decision log.
- **A second model, or a second read?** A second read, by this grader's count. Adding a second Claude review to one Claude review added 3.0 valid issues in total over 9 plans; adding a Codex review added 1.0. A Codex grader agreed with the Claude grader on only 16 of 30 findings, so treat this as one grader's view.
- **Who uses fewer tokens?** Claude used about one sixth of Codex's tokens (2,417 against 14,184 median), but Codex's total is mostly cached input. Codex does not report cost, so I cannot compare dollars.
- **Does it notice a high-stakes plan?** After one rewording, both models labelled 16 of 16 plans correctly. But I changed the wording after seeing how the first one did on 12 of those plans. Only 4 were new, and I wrote and labelled them.

**Does planning give better code on small tasks?** No. Six small functions, each built twice in four ways (12 runs per way), hidden tests as the judge. All 48 first builds passed. The extra steps cost 3 to 15 times the tokens.

![Mean tokens per run up to the first build: plain chat 1,575, make this prompt better 5,398, plan without review 5,222, plan with a challenge review 23,533. All 48 first builds passed.](docs/outcome-tokens.svg)

**What if the prompt leaves out a fact, such as a tick rate?** Asking did as well as planning. Plain chat that could not ask passed 2 of 12. Told it may ask, it passed 12 of 12, against 11 for a plan with a questions step and 10 for a reviewed plan, using 0.57 and 0.13 times their tokens.

![First builds passed out of 12 with 95% intervals: plain chat that can't ask 2, plain chat that may ask 12, plan with a questions step 11, plan plus challenge review 10. Total tokens: 99,093; 42,328; 74,323; 337,609.](docs/missing-fact.svg)

Every table, failure and method note is on the [full results page](docs/portfolio-results.md).

## What this does not show

- **It is not independent validation.** The 12 test plans are synthetic and were written with AI help. Two reads of the same plan are related.
- **The AI grading is unchecked.** Claude is both the grader and one of the two reviewers. Codex rejected 8 of 11 Claude-written findings that Claude had accepted, and none of Codex's. Each grader favoured its own family. A blind sheet for a person is ready but not filled in ([details](docs/portfolio-results.md#follow-up-a-second-grader-from-the-other-family-2026-11-20)).
- **"All passed" is not 100%.** 12 of 12 is consistent with a true pass rate as low as 73.5% (exact 95% interval, [all intervals](docs/portfolio-results.md#how-sure-are-the-counts)). The 12 runs are 6 tasks run twice, so the real uncertainty is wider.
- **Large or hard-to-check work is not tested,** and that is where I use the tool. In the missing-fact test the simulated user also answered every question in full, which favours asking.
- **I made mistakes along the way.** My first outcome grader miscounted 21 correct builds as failures. I fixed it and regraded the saved replies.

The [smaller limits](docs/portfolio-results.md#limits) cover the blinding, run order, effort settings and what was not saved.

## Check it yourself

These make no model calls. CI runs the offline tests on Linux, Windows and macOS with Python 3.9 and 3.13.

```sh
python -B -m unittest discover -s tests
python evals/check_numbers.py
```

`check_numbers.py` recomputes a list of quoted lines from this page, the results page and the pilot page out of the saved runs, and fails if one no longer matches. It does not check the figures or sentences that are not on its list. To run the live benchmark yourself, see the [benchmark folder](evals/plan-review/) and the [client verification guide](docs/verification.md).

| Folder | What it holds |
| --- | --- |
| [`.claude/skills/challenge/`](.claude/skills/challenge/) | The skill: `SKILL.md`, the reviewer prompt and two small Python files |
| [`.agents/skills/challenge/`](.agents/skills/challenge/) | A pointer so Codex finds the same skill inside a clone |
| [`evals/`](evals/) | Benchmark runner, scoring rules, outcome tests and the number checker |
| [`runs/`](runs/) | Every saved reply, usage file and grading row ([what each folder holds](runs/README.md)) |
| [`challenge/`](challenge/) | Unedited outputs of the tool on my own plans ([map](challenge/README.md)) |
| [`docs/`](docs/) | Write-ups and figures. [how-it-works.html](docs/how-it-works.html) is the source of the PDF and the two PNG diagrams |
| [`tests/`](tests/) | Offline tests |
| [`.claude-plugin/`](.claude-plugin/) | Files for the one-command install |

What changed and when is in the [changelog](CHANGELOG.md).

## How this was built

I set the question, the constraints and the stop rules, and I judged the issues on my own plans. Claude Code and ChatGPT (through Codex CLI) did most of the implementation and wrote the synthetic plans. The numbers come from saved runs in this repo.

## Licence

[MIT](LICENSE)
