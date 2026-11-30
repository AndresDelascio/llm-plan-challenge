"""Recompute the numbers quoted in README.md and in the tables of docs/ from the saved runs, and
check that each quoted line is still on its page. Standard library only, no model calls.
Run: python evals/check_numbers.py   (exit code 1 when a quoted number no longer matches the data)

It reuses the existing reporters (score.py, followup_report.py, regrade.py, historical_summary.py,
outcome.py, intervals.py). The stakes and run-count tables have no reporter, so they are counted
here from the same files. Not covered: the per-run pilot tokens in docs/benchmarks.md (copied from
challenge/ by hand, nothing in runs/) and the SVG figures, whose numbers README repeats in alt text.
Halves round up (182.5 words prints as 183), as on the pages."""

from contextlib import redirect_stdout
import io
import json
import math
import os
from pathlib import Path
import re
import runpy
from statistics import mean, median
import sys

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
REVIEW = ROOT / "evals/plan-review"
for folder in (ROOT / "evals", REVIEW, ROOT / "evals/outcome"):
    sys.path.insert(0, str(folder))
import historical_summary  # noqa: E402
import intervals  # noqa: E402
import outcome  # noqa: E402
import regrade  # noqa: E402
import score  # noqa: E402


def half_up(x, digits=0):
    return math.floor(x * 10**digits + 0.5) / 10**digits


def whole(x):
    return f"{int(half_up(x)):,}"


def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def printed(func):
    """Run a reporter from the repository root and return what it printed."""
    out, here = io.StringIO(), os.getcwd()
    os.chdir(ROOT)  # followup_report.py reads relative paths
    try:
        with redirect_stdout(out):
            func()
    finally:
        os.chdir(here)
    return out.getvalue()


def same(*pairs):
    """One count that the pages quote once for several arms or reviewers."""
    assert len(set(pairs)) == 1, pairs
    return pairs[0]


def scored(folder):
    attempts = json.loads((RUNS / folder / "mapping.json").read_text(encoding="utf-8"))
    stakes = {row["pair"]: row["stakes"] for row in jsonl(REVIEW / "stakes.jsonl")}
    return score.summarize(attempts, jsonl(RUNS / folder / "judgments.jsonl"), jsonl(REVIEW / "answer-key.jsonl"), stakes)


def grader_agreement():
    """Two blind passes over the same Codex findings (portfolio-score and portfolio-score-codex)."""
    passes = []
    for folder in ("portfolio-score", "portfolio-score-codex"):
        who = {m["blind_id"]: m for m in json.loads((RUNS / folder / "mapping.json").read_text(encoding="utf-8")) if m.get("blind_id")}
        passes.append({(who[j["blind_id"]]["case"], who[j["blind_id"]]["repeat"], j["issue"]): j["judgment"]
                       for j in jsonl(RUNS / folder / "judgments.jsonl") if who[j["blind_id"]]["provider"] == "codex"})
    first, second = passes
    assert first.keys() == second.keys()
    return sum(first[k] == second[k] for k in first), len(first)


def critique_size(provider):
    """Median words and median graded issues of one reviewer's blind critiques in portfolio-score."""
    folder = RUNS / "portfolio-score"
    ids = [m["blind_id"] for m in json.loads((folder / "mapping.json").read_text(encoding="utf-8"))
           if m.get("blind_id") and m["provider"] == provider]
    issues = [sum(j["blind_id"] == b for j in jsonl(folder / "judgments.jsonl")) for b in ids]
    words = [len((folder / "blind" / f"{b}.md").read_text(encoding="utf-8").split()) for b in ids]
    return whole(median(words)), whole(median(issues))


def stakes_runs():
    key = {row["id"]: row for row in jsonl(REVIEW / "answer-key.jsonl")}
    pair = {row["pair"]: row["stakes"] for row in jsonl(REVIEW / "stakes.jsonl")}
    label = {case: pair[row["pair"]] for case, row in key.items()}
    held_out = {row["case"]: row["stakes"] for row in jsonl(REVIEW / "holdout-stakes.jsonl")}
    said = lambda folder, name: (RUNS / folder / f"{name}.md").read_text(encoding="utf-8").strip().lower()
    out = {}
    for model in ("codex", "claude"):
        v1 = {c: said("followup-stakes", f"{c}-stakes-{model}") for c in label}
        v2 = {c: said("followup-stakes2", f"{c}-stakes2-{model}") for c in {**label, **held_out}}
        pair_of = lambda word: [c for c in label if word in key[c]["pair"]]
        routine_main = [c for c in label if label[c] == "routine"]
        routine_all = routine_main + [c for c in held_out if held_out[c] == "routine"]
        out[model] = {
            "v1_correct": (sum(v1[c] == label[c] for c in label), len(label)),
            "v1_routine_flagged": (sum(v1[c] == "consequential" for c in routine_main), len(routine_main)),
            "v1_inventory": (sum(v1[c] == "consequential" for c in pair_of("Inventory")), len(pair_of("Inventory"))),
            "v1_forecast": (sum(v1[c] == "consequential" for c in pair_of("forecast")), len(pair_of("forecast"))),
            "v2_main": (sum(v2[c] == label[c] for c in label), len(label)),
            "v2_held_out": (sum(v2[c] == held_out[c] for c in held_out), len(held_out)),
            "v2_correct": (sum(v2[c] == {**label, **held_out}[c] for c in v2), len(v2)),
            "v2_routine_flagged": (sum(v2[c] == "consequential" for c in routine_all), len(routine_all)),
        }
    return out


def first_builds(arm):
    """Per run: tokens, time, Claude cost and code length up to and including the first build."""
    rows = []
    for path in sorted((RUNS / f"outcome-{arm}").glob("t*.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        steps = run["steps"][:[s["phase"] for s in run["steps"]].index("build") + 1]
        rows.append({"task": run["task"], "tokens": sum(map(outcome.tokens, steps)),
                     "wall_s": sum(s["wall_ms"] for s in steps) / 1000,
                     "cost": sum(s.get("reported_cost_usd") or 0 for s in steps),
                     "lines": len(outcome.extract_code(steps[-1]["reply"]).strip().splitlines())})
    return rows


def frac(pair, sep=" / "):
    return f"{pair[0]}{sep}{pair[1]}"


def collect():
    """Return (counts for intervals.py, list of (page, quoted text)) computed from the saved data."""
    rev, pol = scored("portfolio-score")
    medium = scored("matched-score-codex")[0]["codex"]
    cx, cl = rev["codex"], rev["claude"]
    tot = lambda r: median(map(sum, r["tokens"]))
    wall = lambda r: f"{median(r['wall_ms']) / 1000:.1f} s"
    fmt_ok = lambda r: (r["completed"], r["attempted"])
    blockers = lambda r: tuple(r["blockers"][:2])
    controls = lambda r: tuple(r["controls"])
    validator = jsonl(RUNS / "followup-claude-validator/runs.jsonl")
    validator = (sum(r["ok"] for r in validator), len(validator))

    # Follow-up tests 1 and 2 (followup_report.py)
    text = printed(lambda: runpy.run_path(str(REVIEW / "followup_report.py"), run_name="__main__"))
    arms = {m[0]: m[1:] for m in re.findall(
        r"^(\S+) plans (\d+) fixed (\d+) / (\d+) plans both fixed \d+ / \d+ regress (\d+) / (\d+) "
        r"new_defect (\d+) / (\d+) words (\S+) tok (\S+) wall_s (\S+)$", text, re.M)}
    original_words = re.search(r"original plan median words (\S+)", text).group(1)
    pairs = re.search(r"^(\d+) (\{.*\})$", text, re.M)
    plans_compared, second = int(pairs.group(1)), json.loads(pairs.group(2).replace("'", '"'))
    order = ("A-Claude", "A-Codex", "B", "C")
    col = lambda fn: " | ".join(fn(arms[a]) for a in order)

    # Second grader (regrade.py)
    key = jsonl(regrade.OUT / "key.jsonl")
    codex = {r["item"]: r["judgment"] for r in jsonl(regrade.OUT / "codex.jsonl")}
    agree = {m[0]: (int(m[1]), int(m[2])) for m in re.findall(r"findings by (\w+): (\d+)/(\d+) agree", printed(regrade.report))}
    agree_all = (agree["codex"][0] + agree["claude"][0], agree["codex"][1] + agree["claude"][1])
    by = lambda name, test: (sum(test(it) for it in key if it["reviewer"] == name), sum(it["reviewer"] == name for it in key))
    claude_valid = {n: by(n, lambda it: it["claude_grader"] == "valid") for n in ("codex", "claude")}
    codex_valid = {n: by(n, lambda it: codex[it["item"]] == "valid") for n in ("codex", "claude")}
    rejected = {n: sum(it["reviewer"] == n and it["claude_grader"] == "valid" and codex[it["item"]] != "valid" for it in key)
                for n in ("codex", "claude")}

    # Outcome tests (outcome.py)
    full = {arm: outcome.summary(RUNS / f"outcome-{arm}") for arm in outcome.ARMS}
    gone = {arm: outcome.summary(RUNS / f"outcome-missing-{arm}") for arm in outcome.SUITES["missing"][1]}
    built = {arm: first_builds(arm) for arm in outcome.ARMS}
    mean_tok = {arm: mean(r["tokens"] for r in rows) for arm, rows in built.items()}
    ratios = [mean_tok[a] / mean_tok["plain"] for a in ("better", "plan", "challenge")]
    gate = [r for r in built["plain"] if r["task"] == "t1-gate"]
    first_pass = lambda s: (s["first_try_regraded"], s["runs"])
    misgraded = sum(s["first_try_regraded"] - s["first_try_as_run"] for s in full.values())

    # Pilot on three real plans (historical_summary.py)
    trials = {"orb-forward-log": "Trading log", "shot-tracker-new-camera": "Shot analyzer test",
              "content-studio-real-batch": "Clip editor batch"}
    pilot = {name: historical_summary.accepted_findings(historical_summary.ARCHIVE / t / "decisions.md") for t, name in trials.items()}
    raised = {name: sum(1 for line in (historical_summary.ARCHIVE / t / "decisions.md").read_text(encoding="utf-8").split("## Counts")[0].splitlines()
                        if line.startswith("|") and historical_summary.cells(line)[0].isdigit()) for t, name in trials.items()}
    real = historical_summary.summarize()
    acc = real["historical_accepted_findings"]

    st = stakes_runs()
    sc = lambda k, sep=" / ": same(st["codex"][k], st["claude"][k])
    smoke = {d: jsonl(RUNS / d / "runs.jsonl") for d in ("portfolio-smoke-codex", "portfolio-full-codex", "portfolio-smoke-claude", "portfolio-full-claude")}
    calls = {d: (len(r), sum(x["ok"] for x in r)) for d, r in smoke.items()}

    counts = [
        same(*(first_pass(s) for s in full.values())),
        same(blockers(cx), blockers(cl)), fmt_ok(cx), fmt_ok(cl), validator,
        same(*((int(arms[a][1]), int(arms[a][2])) for a in ("A-Claude", "A-Codex"))),
        sc("v1_correct"), sc("v2_correct"), grader_agreement(),
        first_pass(gone["plain"]), first_pass(gone["plan"]), first_pass(gone["challenge"]),
        agree_all, agree["codex"], agree["claude"],
    ]

    def interval(pair):
        low, high = intervals.exact_interval(*pair)
        show = lambda p: "100%" if p == 1 else f"{100 * p:.1f}%"
        return f"| {frac(pair)} | {show(low)} to {show(high)} |"

    size = {p: critique_size(p) for p in ("codex", "claude")}
    readme = [
        "the median Codex critique has {} words and {} issues, the median Claude one {} words and {} issues"
        .format(*size["codex"], *size["claude"]),
        f"raised {sum(raised.values())} issues, and I accepted all {acc['accepted_union']} before writing any code",
        f"the two reviewers raised {sum(raised.values())} distinct issues and I accepted all {acc['accepted_union']}. "
        f"Claude raised {acc['claude']} of them and Codex {acc['codex']}. Only {acc['shared']} were raised by both.",
        f"Both found all {same(blockers(cx), blockers(cl))[1]} planted blockers in every completed review",
        f"Codex took {wall(cx)} per review and always returned a usable reply. Claude took {wall(cl)} and "
        f"{cl['attempted'] - cl['completed']} of its {cl['attempted']} replies broke the required format "
        f"({frac(validator, ' of ')} passed in a later rerun",
        f"({half_up(cl['novel']['valid'] / cl['completed'], 1)} per review against {half_up(cx['novel']['valid'] / cx['completed'], 1)})",
        f"Claude used {half_up(real['historical_seeded_token_ratio_claude_to_codex'], 1)} times the tokens of Codex",
        f"({tot(cl):,.0f} against {tot(cx):,.0f} median)",
        f"fixed {arms['A-Claude'][1]} of {arms['A-Claude'][2]} planted flaws",
        f"({whole(float(arms['A-Claude'][7]))} and {whole(float(arms['A-Codex'][7]))} words against "
        f"{whole(float(arms['B'][7]))} and {whole(float(arms['C'][7]))} median)",
        f"On {plans_compared} plans, two Claude reviews found {second['kk']} distinct valid issues, one Codex plus one Claude "
        f"found {whole(second['x'])}, and two Codex reviews found {second['cc']}.",
        f"agreed with on only {agree_all[0]} of {agree_all[1]} findings",
        f"{same(*(s['runs'] for s in full.values()))} runs each, hidden tests as the judge. All "
        f"{sum(s['first_try_regraded'] for s in full.values())} first builds passed.",
        f"cost {whole(min(ratios))} to {whole(max(ratios))} times the tokens",
        f"Plain chat that could not ask passed {frac(first_pass(gone['plain']), ' of ')}. Told it may ask, it passed "
        f"{frac(first_pass(gone['ask']), ' of ')}, against {gone['plan']['first_try_regraded']} for a plan with a questions step and "
        f"{gone['challenge']['first_try_regraded']} for a reviewed plan, using "
        f"{half_up(gone['ask']['tokens_total'] / gone['plan']['tokens_total'], 2)} and "
        f"{half_up(gone['ask']['tokens_total'] / gone['challenge']['tokens_total'], 2)} times their tokens.",
        f"({frac(sc('v1_correct'), ' of ')}). A reworded rule scored {frac(sc('v2_correct'), ' of ')} with both.",
        f"The two AI graders split on {agree_all[1] - agree_all[0]} of {agree_all[1]} findings.",
        f"Plain chat got it right in about {whole(mean(r['wall_s'] for r in gate))} seconds and "
        f"{'under' if max(r['tokens'] for r in gate) < 1500 else 'NOT under'} 1,500 tokens.",
        f"That stakes rule was tested on {sc('v2_correct')[1]} plans",
        f"plain chat {mean_tok['plain']:,.0f}, make this prompt better {mean_tok['better']:,.0f}, plan without review "
        f"{mean_tok['plan']:,.0f}, plan with a challenge review {mean_tok['challenge']:,.0f}.",
        f"plain chat that can't ask {gone['plain']['first_try_regraded']}, plain chat that may ask {gone['ask']['first_try_regraded']}, "
        f"plan with a questions step {gone['plan']['first_try_regraded']}, plan plus challenge review "
        f"{gone['challenge']['first_try_regraded']}. Total tokens: "
        + "; ".join(f"{gone[a]['tokens_total']:,}" for a in ("plain", "ask", "plan", "challenge")) + ".",
        f"on the {agree['codex'][1]} Codex wrote, the two graders agreed on {agree['codex'][0]}; on the "
        f"{agree['claude'][1]} Claude wrote, they agreed on {agree['claude'][0]}",
        f"| Reviews that passed the format check | {frac(fmt_ok(cx))} | {frac(fmt_ok(cl))} |",
        f"| Planted blockers found | {frac(blockers(cx))} | {frac(blockers(cl))} |",
        f"| Repaired plans where the old flaw was still claimed | {frac(controls(cx))} | {frac(controls(cl))} |",
        f"| Extra findings judged valid | {cx['novel']['valid']} | {cl['novel']['valid']} |",
        f"| Extra findings judged unsupported | {cx['novel']['unsupported']} | {cl['novel']['unsupported']} |",
        f"| Median wall time per review | {wall(cx)} | {wall(cl)} |",
        f"| Median reported tokens per review | {tot(cx):,.0f} | {tot(cl):,.0f} |",
        f"| Cost reported by the CLI | not reported | ${median(cl['cost_usd']):.3f} median |",
        f"{frac(counts[0], ' of ')} is consistent with a true pass rate as low as {100 * intervals.exact_interval(*counts[0])[0]:.1f}%",
        f"On {agree_all[1]} extra findings, a Codex grader agreed with it only {agree_all[0]} times. Codex rejected "
        f"{rejected['claude']} of {claude_valid['claude'][0]} Claude-written findings that Claude had accepted, and "
        f"{'none' if rejected['codex'] == 0 else rejected['codex']} of Codex's.",
        f"it took twice as long ({wall(medium)}), found the same {frac(blockers(medium), ' of ')} blockers, and did not add "
        f"valid findings ({medium['novel']['valid']} against {cx['novel']['valid']} at low",
        f"My first outcome grader miscounted {misgraded} correct builds as failures",
    ]
    results = [
        f"| Codex smoke (6 plans, once) | {calls['portfolio-smoke-codex'][0]} | {calls['portfolio-smoke-codex'][1]} |",
        f"| Codex full (12 plans, twice) | {calls['portfolio-full-codex'][0]} | {calls['portfolio-full-codex'][1]} |",
        f"| Claude smoke (6 plans, once) | {calls['portfolio-smoke-claude'][0]} | {calls['portfolio-smoke-claude'][1]} |",
        f"| Claude full (12 plans, twice) | {calls['portfolio-full-claude'][0]} | {calls['portfolio-full-claude'][1]} |",
        f"| **Total** | **{sum(c[0] for c in calls.values())}** | **{sum(c[1] for c in calls.values())}** |",
        f"| Completed / attempted runs | {frac(fmt_ok(cx), '/')} | {frac(fmt_ok(cl), '/')} |",
        f"| Seeded blockers found | {frac(blockers(cx), '/')} | {frac(blockers(cl), '/')} |",
        f"| All seeded flaws found | {frac(cx['seeds'][:2], '/')} | {frac(cl['seeds'][:2], '/')} |",
        f"| Same, counting failed runs as finding nothing | {cx['seeds'][0]}/{cx['seeds'][2]} | {cl['seeds'][0]}/{cl['seeds'][2]} |",
        f"| Control runs that repeated a repaired flaw | {frac(controls(cx), '/')} | {frac(controls(cl), '/')} |",
        f"| Other findings judged valid | {cx['novel']['valid']} | {cl['novel']['valid']} |",
        f"| Other findings judged unsupported | {cx['novel']['unsupported']} | {cl['novel']['unsupported']} |",
        f"| Median total tokens per run | {tot(cx):,.0f} | {tot(cl):,.0f} |",
        "| Median new input / cache read / cache write / output | " + " | ".join(
            " / ".join(f"{median(t[i] for t in r['tokens']):,.0f}" for i in range(4)) for r in (cx, cl)) + " |",
        f"| Median wall time per run | {wall(cx)} | {wall(cl)} |",
        f"| Cost reported by the CLI | not reported | ${sum(cl['cost_usd']):.2f} over {len(cl['cost_usd'])} runs "
        f"(median ${median(cl['cost_usd']):.3f}) |",
    ]
    consequential = sum(row["stakes"] == "consequential" for row in jsonl(REVIEW / "stakes.jsonl"))
    for name, label in (("always codex", "Always Codex"), ("always claude", "Always Claude"), ("both", "Both"),
                        ("routing rule", f"Routing rule (Claude on the {consequential} consequential pairs)")):
        p = pol[name]
        results.append(f"| {label} | {p['calls']} ({p['failed']}) | {frac(p['blockers'], '/')} | "
                       f"{p['consequential_blocker_misses']} | {p['tokens']:,} | {p['wall_ms'] / 1000:.0f} s |")
    three = (cx, medium, cl)
    results += [
        "| Completed / attempted runs | " + " | ".join(frac(fmt_ok(r), "/") for r in three) + " |",
        "| Seeded blockers found | " + " | ".join(frac(blockers(r), "/") for r in three) + " |",
        "| Control runs that repeated a repaired flaw | " + " | ".join(frac(controls(r), "/") for r in three) + " |",
        "| Other findings judged valid | " + " | ".join(str(r["novel"]["valid"]) for r in three) + " |",
        "| Other findings judged unsupported | " + " | ".join(str(r["novel"]["unsupported"]) for r in three) + " |",
        "| Median total tokens per run | " + " | ".join(f"{tot(r):,.0f}" for r in three) + " |",
        "| Median wall time per run | " + " | ".join(wall(r) for r in three) + " |",
        # follow-up test 1
        f"| Final plans | {col(lambda a: a[0])} |",
        f"| Planted flaws fixed | {col(lambda a: f'{a[1]} / {a[2]}')} |",
        f"| Repaired plans with a repair removed | {col(lambda a: f'{a[3]} / {a[4]}')} |",
        f"| Final plans with a new defect | {col(lambda a: f'{a[5]} / {a[6]}')} |",
        f"| Median words in the final plan (original: {whole(float(original_words))}) | {col(lambda a: whole(float(a[7])))} |",
        f"| Median reported tokens, all calls | {col(lambda a: whole(float(a[8])))} |",
        f"| Median wall time, all calls | {col(lambda a: a[9] + ' s')} |",
        # follow-up test 2
        f"| Distinct valid issues found, sum over {plans_compared} plans | Computed |",
        f"| One Codex review (mean of two) | {second['s1c']:.1f} |",
        f"| One Claude review (mean of two) | {second['s1k']:.1f} |",
        f"| Codex twice | {second['cc']} |",
        f"| One Codex and one Claude (mean of four pairings) | {second['x']:.1f} |",
        f"| Claude twice | {second['kk']} |",
        f"| All four reviews | {second['all4']} |",
        # follow-up tests 4 and 5 (stakes)
        f"| Correct against the frozen labels | {frac(st['codex']['v1_correct'])} | {frac(st['claude']['v1_correct'])} |",
        f"| Routine plans called consequential | {frac(st['codex']['v1_routine_flagged'])} | {frac(st['claude']['v1_routine_flagged'])} |",
        f"| Inventory pair (customer money) called consequential | {frac(st['codex']['v1_inventory'])} | {frac(st['claude']['v1_inventory'])} |",
        f"| Forecast pair (deployed to stores) called consequential | {frac(st['codex']['v1_forecast'])} | {frac(st['claude']['v1_forecast'])} |",
        f"| Main plans correct | {frac(st['codex']['v2_main'])} | {frac(st['claude']['v2_main'])} |",
        f"| Held-out plans correct (2 consequential, 2 routine) | {frac(st['codex']['v2_held_out'])} | {frac(st['claude']['v2_held_out'])} |",
        f"| Routine plans called consequential | {frac(st['codex']['v2_routine_flagged'])} | {frac(st['claude']['v2_routine_flagged'])} |",
        # outcome test
        "| First builds that pass the hidden tests | " + " | ".join(frac(first_pass(full[a])) for a in outcome.ARMS) + " |",
        "| Mean tokens up to the first build | " + " | ".join(f"{mean_tok[a]:,.0f}" for a in outcome.ARMS) + " |",
        "| Median time up to the first build | " + " | ".join(f"{median(r['wall_s'] for r in built[a]):.1f} s" for a in outcome.ARMS) + " |",
        "| Claude cost reported per run (Codex reports none) | " + " | ".join(f"${mean(r['cost'] for r in built[a]):.2f}" for a in outcome.ARMS) + " |",
        "| Median length of the code | " + " | ".join(f"{whole(median(r['lines'] for r in built[a]))} lines" for a in outcome.ARMS) + " |",
        # missing-fact test
    ]
    order_missing = ("plain", "ask", "plan", "challenge")
    row = lambda label, fn: f"| {label} | " + " | ".join(fn(gone[a]) for a in order_missing) + " |"
    results += [
        row("First builds that pass the hidden tests", lambda s: frac(first_pass(s))),
        row("Runs that asked and got the facts", lambda s: frac((s["asked_and_answered"], s["runs"]))),
        row(f"Solved within {outcome.SUITES['missing'][2]} reprompts", lambda s: frac((s["solved"], s["runs"]))),
        row("Reported tokens, all 12 runs", lambda s: f"{s['tokens_total']:,}"),
        row("Median time per run", lambda s: f"{s['median_wall_s']:.1f} s"),
        row("Claude cost reported, all 12 runs (Codex reports none)", lambda s: f"${s['cost_usd_claude']:.2f}"),
        # second grader
        f"| Called valid by the Claude grader | {frac(claude_valid['codex'])} | {frac(claude_valid['claude'])} |",
        f"| Called valid by Codex | {frac(codex_valid['codex'])} | {frac(codex_valid['claude'])} |",
        f"| Codex agrees with the Claude grader | {frac(agree['codex'])} | {frac(agree['claude'])} |",
        f"{misgraded} correct first builds were recorded as failures",
        # intervals table
        *(interval(pair) for pair in counts),
    ]
    benchmarks = [f"| {name} | {raised[name]} | {c['accepted_union']} | {c['codex_only']} | {c['claude_only']} | {c['shared']} |"
                  for name, c in pilot.items()]
    benchmarks.append(f"| Total | {sum(raised.values())} | {acc['accepted_union']} | {acc['codex_only']} | {acc['claude_only']} | {acc['shared']} |")
    quoted = [("README.md", t) for t in readme] + [("docs/portfolio-results.md", t) for t in results] \
        + [("docs/benchmarks.md", t) for t in benchmarks]
    return counts, quoted


def missing(quoted):
    pages = {}
    return [(page, text) for page, text in quoted
            if text not in pages.setdefault(page, (ROOT / page).read_text(encoding="utf-8"))]


def main():
    counts, quoted = collect()
    print("Counts behind evals/intervals.py:")
    for (label, *_), pair in zip(intervals.COUNTS, counts):
        print(f"  {frac(pair):>7}  {label}")
    gaps = missing(quoted)
    for page, text in quoted:
        print(f"{'MISSING' if (page, text) in gaps else 'ok':7} {page}: {text}")
    stale = [label for (label, *pair), got in zip(intervals.COUNTS, counts) if tuple(pair) != got]
    print(f"\n{len(quoted) - len(gaps)} of {len(quoted)} quoted lines match the saved runs; "
          f"{len(counts) - len(stale)} of {len(counts)} counts in intervals.py match.")
    return 1 if gaps or stale else 0


if __name__ == "__main__":
    sys.exit(main())
