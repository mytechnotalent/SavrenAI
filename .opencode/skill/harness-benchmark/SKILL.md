---
name: harness-benchmark
description: Use when evaluating SavrenAI as an agent harness against global harness-engineering benchmarks, choosing which benchmark to run, interpreting paired campaign results, or turning a measured failure into a tested harness improvement. Covers Harness-Bench, FrontierHarness Eval, OpenBench, ModelDial, PLE, Nexus, and the official capability suites such as BFCL.
---

# Harness benchmark engineering

This skill is for measuring the harness, not the model. It keeps the two
ladders separate and refuses to turn a small paired run into a leaderboard
claim.

## Rule 0: separate the two ladders

- **Ladder A: harness ranking.** Fix the model, tasks, tools, timeout, and
  budget. Compare harness configurations. This is the only ladder SavrenAI
  can win on engineering alone.
- **Ladder B: absolute leaderboard.** Submit a model plus harness to an
  official board. The score belongs to the system, and the model must be
  named with it. A strong model can carry a weak harness, and a weak model
  can cap a strong harness.

Never present a Ladder A result as a Ladder B rank. Never present a
20-task sample as a full-suite score.

## Global harness benchmarks

There is no single ISO-style global benchmark. These are the closest public
harness-only or harness-aware comparisons as of late 2026.

| Benchmark | What it fixes | Scope | Signal | Caveat |
| --- | --- | --- | --- | --- |
| Harness-Bench (`harness-bench.ai`, arXiv 2605.27922) | Task inputs, budgets, scoring; harness keeps its own prompts, tools, context, recovery | 300 tasks, 7 native harnesses x 10 models, 20,454 runs | Mean score, R0.8, full-credit R1, tokens, requests, cost | One attempt per cell; broad but not repeated |
| FrontierHarness Eval (Runta) | Model, tasks, runtime, attempts | 22 configurations x 5 models x 62 terminal and SWE tasks x 4 attempts, 27,280 runs | Pass rate and cost per task/pass | Terminal-heavy; v1.1 added models |
| OpenBench Harness Bench | Model and task; result-sealed bundles | 8 coding harnesses, 4 models, 5 bundles | Paired scores, time, cost | Coding-only; bundles are not directly comparable |
| ModelDial Harness Rankings | Model paired with DeepSeek Flash 1017 | 23 harnesses, 4 attempts | Weighted task, consistency, time, and cost score | One model; vendor-hosted |
| PLE harness comparison | 85 engineering tasks, 3 runs per pair | 7 harnesses across frontier models | Harness effect per model | Some rubric grading; model-heavy |
| Nexus Harness Benchmark | Workspace, task contract, checks | End-to-end agent systems | Executable evidence plus review | Newer; less standardized |
| LamaSu harness-bench | 8 architectural layers, 15 axes, 37 ablation arms | Control loop, tools, memory, sub-agents, safety, verification | Ablation deltas | Scaffold-stage; not a full ranking |
| Shikhaar HarnessBench | Same LLM, repo, task, tests, environment | Coding harnesses | Correctness, cost, latency, regression safety | Newer; coding-only |

Capability suites are not harness benchmarks. BFCL, SWE-bench, GAIA,
Terminal-Bench, tau2, AgentDojo, and EvalPlus measure a model plus harness
system. Use them for capability evidence, not for a harness-only rank.

## Non-negotiable protocol

A result is citable only when all of these hold.

1. **Pinned.** Record commit, model id, provider, temperature, seed, timeout,
   tool set, and split in `config.json`.
2. **Paired.** Baseline and harness run the same tasks in separate scratch
   workspaces.
3. **Repeated.** At least 5 repeats per task and configuration for a new
   claim. A single run is a pilot, not evidence.
4. **Interval.** Report mean, min, max, and Wilson interval.
5. **Costed.** Record elapsed seconds, prompt tokens, completion tokens, and
   cost per configuration.
6. **Pre-registered.** Write the hypothesis before the run. The kernel writes
   `hypothesis.md` from `RunSpec`.
7. **Isolated.** Benchmark data never reaches the proposer, reviewer,
   adjudicator, or any search-time summary.
8. **Retractable.** A wrong or superseded result is retracted with the same
   visibility as the original.

The six artifacts are `hypothesis.md`, `config.json`, `baseline.jsonl`,
`harness.jsonl`, `summary.json`, and `checker-output.txt`.

## $0 decision tree

1. **Official BFCL single-turn data is available.** Run
   `python -m scripts.bfcl_campaign`. Use `--grade official` when
   `bfcl-eval` is installed, otherwise use a pinned `--data-root` plus the
   local grader only for a pilot.
2. **A case file or workspace manifest exists.** Run
   `python scripts/benchmark_campaign.py --cases ...` or `--manifest ...`.
3. **No model access.** Run the offline suite, the audit, and a scripted
   campaign. Record the result as infrastructure evidence, not a benchmark.
4. **A global harness-only suite is required.** Harness-Bench, OpenBench,
   and FrontierHarness need terminal, Docker, or provider access that may not
   be available at $0. Record "not run" with the missing prerequisite. Do
   not approximate them with a private corpus and call it the global rank.

## Assessment loop

Use this loop for every improvement. One axis at a time.

1. **Baseline.** Run the chosen suite and save the six artifacts.
2. **Classify.** Put every failure in one bucket: capability miss, tool-call
   miss, format miss, crash or timeout, cost overhead, or review regression.
3. **Pick one axis.** Prefer the largest measured gap that a small code change
   can move.
4. **Write the regression test first.** Reproduce the failure offline with a
   deterministic fake client or a checker fixture.
5. **Apply the minimal change behind a flag** when the change could alter
   product behavior.
6. **Rerun paired.** Use 5 repeats and the same pinned model and tasks. Keep
   the old artifacts for the comparison.
7. **Keep or revert.** Keep only if the target axis improves and the other
   axes do not regress. Revert on a negative or flat result, and record the
   negative result.
8. **Record.** Update `docs/evidence.md` and `docs/official-benchmarks.md`
   with the command, model, repeat count, sample size, and exact numbers.

## Interpretation rules

- `citable` in the kernel means the protocol is satisfied. It does not mean
  the sample is representative.
- The official checker is the source of record. The local scorer is a
  conservative proxy.
- The pinned `bfcl-eval` Java parser drops HashMap initializer bodies and
  leaves quotes on string-array elements. Those tasks fail even with correct
  calls; report the limitation instead of hiding it.
- Free-tier endpoints drift. Compare within one paired run, not across hours.
- Cost per pass matters as much as pass rate. A harness that matches accuracy
  at 8x tokens is not a win.
- A harness improvement that only helps one task is noise until it survives
  a repeat and a second task family.

## SavrenAI commands

```bash
python scripts/harness_readiness.py
python scripts/harness_readiness.py --json
python scripts/replay_campaign.py runs/<id>
obench doctor --candidate benchmarks/openbench/savrenai.toml \
  --model deepseek-v4-flash
obench legacy run --task make-it-run \
  --candidate benchmarks/openbench/savrenai.toml \
  --model deepseek-v4-flash --trials 1 --exec local
python -m unittest discover -s tests -v
python .opencode/skill/python-standard/audit_python_standard.py
python -m scripts.bfcl_campaign --categories simple_python --limit 20 \
  --repeats 5 --grade official --hypothesis "<claim>"
python scripts/benchmark_campaign.py --cases <cases.jsonl> \
  --repeats 5 --hypothesis "<claim>" --require-gate
python scripts/benchmark_campaign.py --manifest <manifest.json> \
  --repeats 5 --hypothesis "<claim>" --require-gate
```

`harness_readiness.py` prints the current commit, provider key presence,
BFCL data and checker state, Docker availability, and the newest campaign
summary. Run it before choosing a benchmark; it prevents planning around a
suite that cannot run in this checkout.

The OpenBench candidate is unmetered on the OpenCode Go endpoint and the core
tasks may saturate. A core pass is plumbing evidence, not a global rank.

## Current gaps to attack, in order

1. **Cost per pass.** The 40-task BFCL sample reached 0.890 harness accuracy
   against 0.690 baseline, paired delta +0.200 (16 wins, 0 losses), at 3,686
   prompt tokens per pass. Scale to the full split and repeat the result
   before treating it as stable.
2. **Recovery.** Incremental journals and resume are implemented. The next
   step is per-node checkpoints for the workflow graph.
3. **Parallel tool execution.** Independent reads, greps, and parallel
   function calls still run serially.
4. **Code-bearing review.** Prose review is skipped on code. Add deterministic
   compile, test, lint, and diff checks instead.
5. **Replay.** Recorded campaign summaries replay from their journals with
   `scripts/replay_campaign.py`. The next step is per-node replay for the
   workflow graph.
6. **Workflow graph.** Fan-out and fan-in must earn their cost on a paired
   run, not by intuition.
7. **Code graph.** Repo retrieval must improve recall at equal or lower token
   cost.
8. **OpenBench differentiation.** The 8-task core tier is 8/8 and saturated.
   The Terminal-Bench sample is 4/7: `db-wal-recovery` passes after input
   preservation, `raman-fitting` after destination-path deliverable repair,
   `schemelike-metacircular-eval` after reference comparison, and
   `feal-differential-cryptanalysis` on model reasoning. `count-call-stack`,
   `gcode-to-text`, and `extract-elf` fail for reasoning or normalization.
   Run more terminal tasks and a paired harness arm before using OpenBench as
   a ranking.
9. **Duplicate-call pruning.** Implemented and tested, but the controlled
   `multiple` run gained one pass out of fifty with no clear token win. It
   stays off by default until a larger paired run separates it from noise.

## Checklist

- [ ] The ladder is named: Ladder A or Ladder B.
- [ ] The model, commit, split, seed, and timeout are pinned.
- [ ] The hypothesis existed before the run.
- [ ] At least 5 paired repeats per task.
- [ ] The official checker produced the score, or the local proxy is labeled.
- [ ] Cost and tokens are reported next to accuracy.
- [ ] The sample size is stated, including every limitation.
- [ ] The regression test exists before the fix is called complete.
- [ ] The full offline suite and audit pass.
- [ ] No held-out data reached a search-time stage.
