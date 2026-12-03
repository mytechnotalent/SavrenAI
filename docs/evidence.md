# Evidence

This page records what is proven, what is measured, and what is not yet
proven. Reproduce every number with the commands shown.

## 1. Gate 2 beats gate-1-only selection (proven, deterministic)

`scripts/prove_advantage.py` runs the hard benchmark with a scripted
proposer, reviewer, and adjudicator. The baseline selects the highest
gate-1 score. The adversarial loop rejects a candidate that passes the search
split but fails the validation split, then selects the correct candidate on
the next iteration.

```
python scripts/prove_advantage.py
```

Observed over 3 repeats:

| Selection | Held-out pass rate |
| --- | --- |
| Baseline (gate 1 only) | 0.857 |
| Adversarial (gate 2) | 1.000 |

Deterministic: all repeats produced identical results. Enforced by
`tests/test_advantage_proof.py`.

## 2. Executable reviewer tests beat prose review (proven, deterministic)

The same script uses a flawed candidate that passes the search split. With a
prose-only reviewer it passes gate 1. With a reviewer that emits an executable
unittest (`parse_duration("500ms") == 500`) it fails gate 1.

| Reviewer style | Gate 1 outcome |
| --- | --- |
| Prose only | pass |
| Executable tests | fail |

Enforced by `tests/test_advantage_proof.py`.

## 3. Head-to-head against Pi

Both agents used the same model (`beam-free` through the OpenCode Go
endpoint) and the same tasks. Agents ran in isolated temporary workspaces.

Single-file corpus (`benchmarks/headtohead/`, 7 tasks, 3 runs each):

| Agent | Mean pass rate |
| --- | --- |
| This harness | 0.952 |
| Pi | 0.952 |

Multi-file corpus (`benchmarks/repo/`, 4 tasks with hidden tests):

| Config | This harness | Pi |
| --- | --- | --- |
| Reviewer tests off, full corpus | 3/4 | 3/4 |
| Reviewer tests on, full corpus | 4/4 | 2/4 |
| Reviewer tests off, logreport+verlib | 1/2 | 1/2 |
| Reviewer tests on, logreport+verlib | 2/2 | 1/2 |

Reproduce with `scripts/ab_pi.py`; see the README for the exact command.

## 4. Evidence graph rejects unsupported claims (proven, deterministic)

`meta_harness/evidence_graph.py` checks five rules with no model call:
claim resolution, score provenance, rerun agreement, reviewer-test activity,
and artifact or proposal reuse. Each rule is covered by an offline test in
`tests/test_evidence_graph.py`, including all three verdicts and the
`enforce` ratchet gate.

The graph is recorded automatically after Gate 2. It is a defense, not a
benchmark claim: no campaign has yet measured whether `advisory` or
`enforce` changes task pass rates. The verdict is always written to
`evidence.json`, so a future campaign can compare the modes from recorded
runs instead of asserting a result.

## 5. First citable BFCL campaign (20-task sample, Ladder A)

Command:

```bash
python -m scripts.bfcl_campaign \
  --categories simple_python,multiple,parallel,irrelevance \
  --limit 5 --repeats 5 --grade official --model deepseek-v4.1-flash \
  --hypothesis "On a 20-task BFCL v4 single-turn sample spanning AST and irrelevance, the SavrenAI harness with validation enabled matches or beats the baseline runner at 5 paired repeats." \
  --axis bfcl-single-turn-official --out runs/bfcl-first-citable
```

Pinned commit `9c05664`, model `deepseek-v4.1-flash`, official
`bfcl-eval==2026.3.23` per-task checker, 5 repeats, 20 tasks.

| Config | Mean | Wilson 95% | Prompt tokens | Completion tokens | Elapsed |
| --- | --- | --- | --- | --- | --- |
| Baseline | 0.680 | [0.4615, 0.8405] | 104,583 | 42,306 | 496.4s |
| Harness | 0.750 | [0.5313, 0.8881] | 906,941 | 297,922 | 2,398.8s |

Paired delta: +0.070 (7 wins, 2 losses, 11 ties). Recorded API cost was $0.

This satisfies the protocol's citation floor and the pre-registered
hypothesis. It does not establish a full-suite or leaderboard position. The
harness gained 7 points on this sample at 8.7x the baseline prompt tokens
and 4.8x the baseline elapsed time, so cost per pass is the open problem.
The lean tool prompt and schema validation campaigns test that problem on
the same tasks.

### 5.1 Lean tool prompt and schema validation

The next campaign used the same 20 tasks, model, and 5 repeats at commit
`3123b24`, with a compact function-calling prompt for tool-kind cases and
JSON Schema validation of every call before execution.

| Config | Harness mean | Harness prompt tokens | Tokens per pass | Harness elapsed | Seconds per pass |
| --- | --- | --- | --- | --- | --- |
| Before, commit `9c05664` | 0.750 | 906,941 | 12,092 | 2,398.8s | 32.0 |
| After, commit `3123b24` | 0.790 | 347,793 | 4,402 | 1,214.7s | 15.4 |

Prompt tokens fell 61.7% and elapsed time fell 49.4% while the harness pass
rate rose from 0.750 to 0.790. The baseline moved from 0.680 to 0.720 over
the same period, so the provider drifted upward; the paired delta stayed
+0.070 (6 wins, 3 losses, 11 ties) in both runs. The stable paired delta,
not the absolute move, is the harness result.

The `multiple` tasks improved (for example, `multiple_1` from 0.2 to 0.8),
but `irrelevance_1` regressed from 0.8 to 0.0 because the lean prompt
encouraged a `math.sum` call for a quadratic. The next prompt revision adds
a direct-tool-only rule, and the atomic-batch campaign measures it.

### 5.2 Direct-tool rule and atomic batches

The third campaign used the same 20 tasks, model, and 5 repeats at commit
`6204cef`, with the direct-tool-only prompt rule and atomic batch
validation.

| Config | Harness mean | Paired delta | Harness prompt tokens | Tokens per pass | Harness elapsed | Seconds per pass |
| --- | --- | --- | --- | --- | --- | --- |
| Before, `9c05664` | 0.750 | +0.070 | 906,941 | 12,092 | 2,398.8s | 32.0 |
| Lean prompt, `3123b24` | 0.790 | +0.070 | 347,793 | 4,402 | 1,214.7s | 15.4 |
| Direct rule and atomic batches, `6204cef` | 0.900 | +0.180 | 334,571 | 3,718 | 1,260.9s | 14.0 |

The paired delta moved from +0.070 to +0.180 (8 wins, 1 loss, 11 ties).
`irrelevance_1` recovered from 0.0 to 1.0. `multiple_2` moved from 0.0 to
0.8, `multiple_3` from 0.2 to 0.6, and `multiple_4` from 0.6 to 1.0.
`parallel_3` moved from 0.4 to 0.0 and remains the noisiest task. Prompt
tokens stayed below the previous run, so the direct rule and atomic batches
improved accuracy without increasing cost. `scripts/replay_campaign.py`
replayed the summary exactly.

The sample is still 20 tasks. The next campaign doubles it to 40 tasks at
the same settings before the result is treated as stable.

### 5.3 Forty-task replication

The 40-task campaign used 10 tasks from each of `simple_python`, `multiple`,
`parallel`, and `irrelevance`, the same model and 5 repeats, at commit
`f796d92`.

| Config | Mean | Wilson 95% | Passed | Prompt tokens | Completion tokens | Elapsed | Tokens per pass | Seconds per pass |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline | 0.690 | [0.5354, 0.8113] | 138 | 221,093 | 89,699 | 977.7s | 1,602 | 7.1 |
| Harness | 0.890 | [0.7571, 0.9545] | 178 | 656,028 | 232,805 | 2,193.9s | 3,686 | 12.3 |

Paired delta: +0.200 (16 wins, 0 losses, 24 ties). The registered
hypothesis held: the paired delta is positive and harness prompt tokens per
pass are below 4,500. `scripts/replay_campaign.py` replayed the summary
exactly.

The remaining harness failures are concentrated in `multiple` tasks with
duplicate or over-produced call sets (`multiple_2`, `multiple_3`,
`multiple_4`, `multiple_5`, `multiple_7`) and in two `parallel` tasks where
the model combines what the checker expects as separate calls (`parallel_3`,
`parallel_9`). The opt-in `HARNESS_TOOL_DEDUPE` path is ready for the
duplicate cases but was not enabled in this run. The sample is 40 tasks, not
the full 2,501-task split.

## 6. OpenBench core smoke (8 tasks, 1 trial)

OpenBench is a harness benchmark: it holds the model and task fixed, runs
the harness in a disposable workspace, and lets only `checker.sh` decide
success. SavrenAI is wired through
`benchmarks/openbench/savrenai.toml`.

```bash
set -a; source .env; set +a
obench legacy run \
  --task make-it-run,fix-failing-test,add-feature,make-ci-green,build-a-cli,misleading-error,taskflow,webcore \
  --candidate benchmarks/openbench/savrenai.toml \
  --model deepseek-v4-flash --trials 1 --exec local --timeout 900
```

Pinned candidate commit `dfb359d`, model `deepseek-v4.1-flash` through the
OpenCode Go endpoint, one trial, local execution.

| Harness | Solved | Wilson 95% | Mean wall |
| --- | --- | --- | --- |
| SavrenAI | 8/8 (100%) | [0.676, 1.000] | 63.6s |

Failure taxonomy: zero wrong answers, timeouts, rate limits, infra failures,
or stalls. `make-it-run`, `fix-failing-test`, `add-feature`, `make-ci-green`,
`build-a-cli`, `misleading-error`, `taskflow`, and `webcore` all passed.

This is plumbing evidence, not a global rank. The core tier is small and may
saturate, the run is one trial, the token basis is unmetered because OpenCode
Go is not routed through OpenBench's counting proxy, and there is no paired
harness arm with the same model. The Terminal-Bench imported tier is the
differentiating tier and needs Docker.

### 5.4 Duplicate pruning control (inconclusive)

The duplicate-pruning flag was measured on the 10 `multiple` tasks with the
same model, 5 repeats, and commit `4bb4c21`.

| Dedupe | Harness mean | Passed | Tokens per pass | Paired delta |
| --- | --- | --- | --- | --- |
| Off | 0.80 | 40/50 | 5,620 | +0.72 |
| On | 0.82 | 41/50 | 5,439 | +0.66 |

The harness difference is one pass out of fifty. The baseline moved from 0.08
to 0.16 between the two runs, so the paired deltas are not comparable across
runs. The pre-registered cost bound of 4,000 tokens per pass failed in both
arms; the `multiple` category is more expensive than the mixed sample. The
gain is within noise, so `HARNESS_TOOL_DEDUPE` stays off by default. The
implementation and tests remain available for a larger controlled run.

### 6.1 Terminal-Bench sample (two tasks, one trial)

Five imported Terminal-Bench tasks were run locally to test whether the
core 8/8 transfers to the harder tier.

| Task | Result | Detail |
| --- | --- | --- |
| `terminal-bench/count-call-stack` | fail | 318 unique call sites versus 317 expected. Two independent extraction methods in the agent agreed, so the miss is a task-specific normalization difference, not a parsing crash. |
| `terminal-bench/gcode-to-text` | fail | After deterministic deliverable repair, `out.txt` exists but does not contain the decoded printed text. The repair closed the missing-file gap; the remaining failure is reasoning. |
| `terminal-bench/db-wal-recovery` | pass | Repaired `main.db-wal` and `recovered.json` matched all recovered WAL rows. The input-artifact preservation rule fixed the earlier missing-WAL failure. |
| `terminal-bench/raman-fitting` | pass | `results.json` matched the checker-owned fit parameters. The first attempt failed because the file was missing; destination-path deliverable parsing triggered the repair turn. |
| `terminal-bench/extract-elf` | fail | Included addresses outside the checker-owned reference map, so the ELF extraction used the wrong address base or offset. |
| `terminal-bench/schemelike-metacircular-eval` | pass | All 63 Scheme programs matched via `eval.scm`. The first attempt failed on quote style; the reference-comparison rule fixed it by running the provided `interp.py` against the evaluator. |
| `terminal-bench/feal-differential-cryptanalysis` | pass | The chosen-plaintext attack recovered `key[5]` on all 5 checker trials. This is a research-style crypto task solved without a harness-specific repair. |

The terminal sample is 4/7. Four passes: input-artifact preservation for
`db-wal-recovery`, destination-path deliverable repair for `raman-fitting`,
the model's differential attack for `feal-differential-cryptanalysis`, and
reference comparison for `schemelike-metacircular-eval`. The three failures
are reasoning or normalization: an off-by-one count, a wrong decoded text,
and wrong ELF addresses. None of the runs timed out or hit an infrastructure
or rate-limit failure. The core tier's 8/8 does not transfer to these harder
tasks, but the terminal tier is substantially solvable with deliverable,
side-effect, and reference-comparison discipline. `cancel-async-tasks` was
dropped by OpenBench's admission gate for a load-sensitive checker and was
not scheduled.

## What is not proven

- **World-best.** No independent benchmark, external replication, or
  leaderboard comparison exists. This harness has not been compared with
  Claude Code, Aider, OpenHands, or SWE-bench-style evaluation.
- **Statistical significance.** The multi-file result above is one paired run
  per configuration (plus one focused repeat). Pi's failures were mostly
  600-second timeouts, not wrong code. The BFCL +0.200 delta is a 40-task
  sample with overlapping Wilson intervals; the full 2,501-task split is not
  run.
- **Corpus independence.** The hidden tests were written for this repository.
  They are held out from the agent but not from the authors.
- **Search-time self-improvement at scale.** The offline loop's gain is proven
  on the deterministic hard benchmark, not yet on a large independent corpus.
- **Cost-normalized superiority.** Average latency is reported, but no
  frontier-model, per-dollar comparison exists.

## Frozen protocol (phase 0)

Every comparable run uses these settings:

- Model: `beam-free` through the OpenCode Go OpenAI-compatible endpoint.
- Pi: 1.5.2, `--provider opencode --model beam-free --print --mode text`
  with sessions, context files, extensions, skills, templates, and MCP off.
- Harness: `python -m meta_harness.cli --no-web`.
- Timeout: 600 seconds per agent and task, recorded separately as a timeout
  failure.
- Repeats: 5 per task and configuration; report mean, spread, and timeout
  counts.
- Isolation: every agent runs in a fresh temporary copy of the task
  workspace; hidden tests are injected only after the run.
- Single-file tasks: each agent is asked for one Python block and the code is
  extracted; workspace tasks: the agent edits files in place.

Results from different settings are never mixed.

## Independent corpus v1

Five tasks vendored from real projects, with the projects' own tests as the
hidden oracle (not authored here):

| Task | Source | License | Tests |
| --- | --- | --- | --- |
| itsdangerous_signer | pallets/itsdangerous | BSD-3-Clause | 17 |
| iniconfig_parser | pytest-dev/iniconfig | MIT | 90 |
| packaging_utils | pypa/packaging | Apache-2.0 OR BSD-2-Clause | 79 |
| itsdangerous_serializer | pallets/itsdangerous | BSD-3-Clause | 41 |
| packaging_markers | pypa/packaging | Apache-2.0 OR BSD-2-Clause | 2500 |

Every task fails with the stubbed source and passes with its reference file;
`tests/test_independent_corpus.py` enforces this in CI. This is still a small
sample; phase 1 targets 20-50 tasks.

## Independent corpus v1 results (beam-free)

| Task | This harness | Pi | Our time | Pi |
| --- | --- | --- | --- | --- |
| itsdangerous_signer | 0/1 | 0/1 | 139-191s | 600s timeout |
| iniconfig_parser | 0/1 | 0/1 | 246s | 600s timeout |
| packaging_utils | 0/1 | 0/1 | 274s | 900s timeout |

All three tasks fail for both agents. The harness finishes; Pi times out. This
is a latency and completion signal, not a capability win. The free model is
the limiting factor on real-project tasks.

## Independent corpus with deepseek-v4.1-flash

Clean stubs, default harness settings (answer-time verification off), 1200s,
1 run per task:

| Task | Harness | Pi | Our time | Pi |
| --- | --- | --- | --- | --- |
| itsdangerous_signer | 1/1 | 1/1 | 146s | 55s |
| iniconfig_parser | 0/1 | 1/1 | 276s | 88s |
| packaging_utils | 0/1 | 1/1 | 272s | 47s |

Pi passes all three and is 2-6x faster. The harness passes one. A previous
deepseek run produced a different split (itsdangerous miss, iniconfig and
packaging pass), so single-run variance is large; these numbers are not
stable estimates.

During an earlier run an agent modified the vendored template, contaminating
later runs. Stubs are restored, and `ab_pi.run_guarded` now snapshots and
restores any template that changes during evaluation.

Conclusion: on real repository tasks at this model, Pi is currently equal or
better on capability and clearly better on latency. The offline adversarial
search remains this project's only proven differentiator.

## Model access update

`deepseek-v4.1-flash` is now enabled and works. It is the default model in
`.env.example`. Stronger models remain blocked:

- `big-pickle`: unavailable on the OpenCode Go inference endpoint.
- `claude-fable-5`: listed on the Zen endpoint, but the key returns HTTP 403
  `permission_error` with "Model access is disabled".

## Latency diagnosis (deepseek-v4.1-flash)

Five repeats on itsdangerous, default settings: harness 0.80 (4/5) versus Pi
1.00 (5/5); 239s versus 79s average per task.

Instrumented single runs:

| Run | Calls | Prompt tokens | Model seconds | Wall | Hidden test |
| --- | --- | --- | --- | --- | --- |
| A | 26 | 275k | not recorded | 219s | pass |
| B | 13 | 137k | 181.2 | 184s | fail |

Model time is about 98% of wall time; tool execution and the test runner are
negligible. Per-call latency is roughly 12-14 seconds. Turn count varies
between 13 and 26, and that variance drives both latency and outcome. The
answer-review call is one of those calls; the coding-standards prompt inflates
prompt size but the provider latency is per call, not per token.

Conclusion: the latency gap is a turn-count and provider-latency problem, not
a tooling problem. Reducing turns trades quality against speed, and the
current evidence does not show our extra turns buying reliable quality.

## Lean mode results (deepseek-v4.1-flash)

`--lean` uses a short repo-editing prompt, hides web tools, skips the
text-only answer review after file edits, and asks for few turns.

| Task | Repeats | Harness | Pi | Harness time | Pi time |
| --- | --- | --- | --- | --- | --- |
| itsdangerous_signer | 5 | 0.80 | 1.00 | 116s mean | 155s mean |
| iniconfig_parser | 3 | 0.67 | 1.00 | 177s median | 126s median |
| packaging_utils | 3 | 0.67 | 1.00 | 186s median | 113s median |

Lean mode cuts latency roughly in half versus the default harness on the
first task (239s to 116s) and is sometimes faster than Pi, but it is not
consistently faster and it is less accurate. The remaining gap is agent
workflow quality and turn count, not tooling. This is an opt-in config, not
a claimed default win.

## Beam-free hardening campaign (5 tasks, 5 repeats)

After adding `grep`, `glob`, `list`, `repo_map`, `patch`, fuzzy edits, a
no-edit nudge that restricts tools to edit/write/patch, shell-path
confinement, bounded repair turns, and a beam-free model profile, the
independent corpus was rerun at 600 seconds per task.

| Task | Pass | Runs | Mean seconds | Mean calls |
| --- | --- | --- | --- | --- |
| itsdangerous_signer | 0 | 5 | 26.8 | 12.8 |
| iniconfig_parser | 0 | 5 | 30.9 | 12.8 |
| packaging_utils | 0 | 5 | 21.5 | 12.8 |
| itsdangerous_serializer | 0 | 5 | 21.0 | 12.8 |
| packaging_markers | 0 | 5 | 12.4 | 12.8 |

All 25 runs fail. Failure classes: 24 `tests_fail`, 1 `no_edit`, zero
timeouts, zero provider errors. Twenty-four of 25 runs edited a file, so the
nudge fixed the exploration failure; the remaining gap is incomplete
implementation by `beam-free`, not tool access or latency.

A five-run comparison at 24 turns also scored 0/5 and was slower (mean about
50 seconds), so the 12-turn profile is not the limiting factor. A diagnostic
24-turn run of itsdangerous_signer reached 15 of 17 hidden assertions, which
shows the harness can produce most of the implementation but cannot close the
last edge cases at this model.

Do not claim a capability win from these runs. The harness improvements raise
edit rate and reduce wasted exploration; the model is the ceiling.

## DeepSeek 4.1 Flash campaign (5 tasks, 5 repeats)

Same harness, same profile, after model access was enabled.

| Task | Pass | Runs | Mean seconds | Mean calls |
| --- | --- | --- | --- | --- |
| itsdangerous_signer | 3 | 5 | 86.3 | 14.2 |
| packaging_utils | 2 | 5 | 174.6 | 21.6 |
| itsdangerous_serializer | 2 | 5 | 154.5 | 21.8 |
| iniconfig_parser | 0 | 5 | 186.5 | 22.2 |
| packaging_markers | 0 | 5 | 205.9 | 21.8 |

Overall: **7/25 pass (28%)**, mean 161.5 seconds, 20.3 calls, about 200k
prompt and 12.3k completion tokens per run. Every failure is `tests_fail`;
there are zero timeouts, provider errors, or no-edit runs. The harness
mechanics work; the remaining gap is implementation quality on these real
projects.

For comparison, beam-free scored 0/25 under the same harness (22.5 seconds
mean, 12.8 calls). Pi's earlier single-run sample passed 3/3 on a three-task
subset at 47-118 seconds, so Pi remains faster and likely stronger. A 5x5 Pi
comparison is still required before any head-to-head claim.

## Head-to-head: DeepSeek 4.1 Flash, 5 tasks x 5 repeats

Pi was run against the same manifest with the same model id
(`deepseek-v4.1-flash`) through a custom OpenCode Go provider that supplies
the required `x-opencode-session` header. Both agents ran five repeats per
task at a 900-second timeout.

| Task | Harness | Pi |
| --- | --- | --- |
| itsdangerous_signer | 3/5 | 5/5 |
| iniconfig_parser | 0/5 | 5/5 |
| packaging_utils | 2/5 | 5/5 |
| itsdangerous_serializer | 2/5 | 5/5 |
| packaging_markers | 0/5 | 5/5 |
| **Overall** | **7/25 (28%)** | **25/25 (100%)** |

Mean wall time: harness 161.5 seconds, Pi 204.7 seconds. This Pi result is
**not a valid capability baseline**. Its trajectory shows `find /`, reading
the installed `iniconfig` package, and `curl`-ing the upstream source and
tests from GitHub before editing. Pi copied the reference implementation.

A fair rerun with Pi's bash/shell tool disabled (`--tools read,write,edit`)
and no network use scored 2/5 on the first repeat, the same as the harness's
first repeat. Both agents fail iniconfig_parser and packaging_markers, and
they pass different tasks. A rigorous comparison still requires a shared
filesystem/network sandbox for both agents.

Failure review showed two harness-specific causes worth fixing: the model
sometimes asked for clarification although the CLI advertises no `ask` tool,
and some edits introduced Python syntax errors. The harness now tells the
model to proceed when `ask` is unavailable and rejects Python writes, edits,
or patches that do not compile.

A focused five-repeat rerun after those fixes scored 1/5 on iniconfig_parser
(up from 0/5) and 0/5 on packaging_markers. The fixes remove two failure
modes but do not close the capability gap.

Reproduce Pi with the same model through a custom provider in
`~/.pi/agent/models.json`:

```json
{
  "providers": {
    "opencode-go-manual": {
      "baseUrl": "https://opencode.ai/inference/go/openai/v1",
      "api": "openai-completions",
      "apiKey": "OPENCODE_API_KEY",
      "headers": {"x-opencode-session": "pi-benchmark-session"},
      "models": [{"id": "deepseek-v4.1-flash"}]
    }
  }
}
```

## Fair Pi baseline (no shell)

Pi was rerun with bash disabled (`--tools read,write,edit`) and a no-network
instruction, so it could not search the host or fetch upstream references.

| Task | Pi | Harness (flash) |
| --- | --- | --- |
| itsdangerous_signer | 3/5 | 3/5 |
| iniconfig_parser | 0/5 | 0/5 |
| packaging_utils | 4/5 | 2/5 |
| itsdangerous_serializer | 4/5 | 2/5 |
| packaging_markers | 1/5 | 0/5 |
| **Overall** | **12/25 (48%)** | **7/25 (28%)** |

Mean time: Pi 221.4 seconds, harness 161.5 seconds. The harness remains
faster, but Pi is ahead on capability. Pi's earlier 25/25 result is invalid:
its trace downloaded upstream source and tests and copied the reference.

Configuration experiments that did not close the gap:

- Harness at 40 turns: 2/5, slower.
- Lean prompt: 1/5.
- Coding standards disabled: 1/5.
- `deepseek-v4-pro`: 1/5, much slower.

Conclusion: the harness has no fair win over Pi on this corpus yet. The gap
is agent workflow and task completion, not missing tools or turn budget.

## Experiments that did not beat the fair baseline

- Reading the project's existing tests first plus ranged reads: 0/10 on
  packaging_utils and itsdangerous_serializer, so the prompt change was
  reverted; ranged reads remain available as a tool.
- 40 turns: 2/5, slower.
- Lean prompt: 1/5.
- Coding standards disabled: 1/5.
- `deepseek-v4-pro`: 1/5, much slower.

## Shared test sandbox and auto-verify experiment

Added an opt-in project-test loop: after the agent finishes, run the
workspace's own tests (pytest or unittest), and on failure apply bounded
repair turns. Tests can run in a Docker sandbox (`savrenai-test`) with
`--network none`, a writable workspace mount, and the same resource limits as
the gate.

One repeat on the five-task corpus with auto-verify and the Docker sandbox:

| Task | Result | Seconds | Calls |
| --- | --- | --- | --- |
| itsdangerous_signer | pass | 416.9 | 64 |
| iniconfig_parser | fail | 655.6 | 75 |
| packaging_utils | fail | 438.2 | 49 |
| itsdangerous_serializer | fail | 343.8 | 39 |
| packaging_markers | fail | 521.9 | 68 |

1/5 pass, much slower than the baseline. The visible project tests are
incomplete and the repair loop thrashes on them. Auto-verify stays off by
default; the sandbox and ranged reads remain available as opt-in tools.

## Same-model comparison on DeepSeek V4 Pro

Both agents were rerun with `deepseek-v4-pro`; Pi used read/write/edit with
no shell or network access.

| Task | Harness | Pi |
| --- | --- | --- |
| itsdangerous_signer | 1/1 | 1/1 |
| iniconfig_parser | 0/1 | 0/1 |
| packaging_utils | 0/1 | 1/1 |
| itsdangerous_serializer | 0/1 | 1/1 |
| packaging_markers | 0/1 | 0/1 |
| **Overall** | **1/5 (20%)** | **3/5 (60%)** |

Mean time: harness 328 seconds, Pi 395 seconds. The stronger model does not
close the gap; the harness gets slower without matching Pi's completion rate.
This reinforces that the limiting factor is agent workflow, not model tier.

## Repo-mode experiment

Added an opt-in `--repo` mode that replaces the ask/project-folder/coding
standards prompt with an existing-repository prompt and no standards.

One repeat on the five-task corpus: 1/5 (itsdangerous_signer only), mean
117 seconds. It stopped early on iniconfig_parser (8 calls) and
packaging_utils (6 calls) without implementing the requested behavior. The
default prompt remains better. Repo mode stays opt-in and is not a fix.

## Compaction and nudge fixes (5 tasks, 5 repeats)

Pinned system + initial user + the latest user instruction during compaction,
allowed read/grep/glob and test commands after the exploration nudge, and
added a per-profile context budget. Full rerun with DeepSeek 4.1 Flash:

| Task | Pass | Runs | Mean seconds | Mean calls |
| --- | --- | --- | --- | --- |
| itsdangerous_signer | 5 | 5 | 116.6 | 22.2 |
| itsdangerous_serializer | 2 | 5 | 139.5 | 22.2 |
| iniconfig_parser | 0 | 5 | 232.0 | 22.2 |
| packaging_utils | 0 | 5 | 194.0 | 22.2 |
| packaging_markers | 0 | 5 | 207.3 | 22.2 |

Overall: **7/25 (28%)**, mean 177.9 seconds, 22.2 calls. Same aggregate as
the baseline. Signer improved from 3/5 to 5/5; packaging_utils regressed from
2/5 to 0/5; the others are unchanged. The earlier 3/5 first repeat was
sampling variance, not a gain.

## Corpus gate

`scripts/corpus_gate.py` runs the harness and the fair Pi baseline, writes a
JSON report, and exits nonzero unless the harness clears an absolute pass
rate and a required gain.

```bash
python -m scripts.corpus_gate \
  --manifest benchmarks/independent/manifest.json \
  --repeats 5 --timeout 900 --min-pass 0.52
```

Fair Pi must be installed and configured with the OpenCode Go provider that
sets `x-opencode-session`; the default command uses `--tools read,write,edit`
so Pi cannot copy host packages or fetch upstream references.

## Config search engine

`scripts/search_harness.py` evaluates a configuration grid on a manifest and
returns a Pareto archive over pass rate and elapsed time. Configs vary
environment variables and CLI arguments (verification on/off, draft count,
turn budget). Unit tests cover ranking, averaging, and invalid configs. The
independent-corpus campaign has not yet been run at scale.

## Phase 0 pilot log (honest)

- A 2-repeat pilot at a 300-second timeout was invalid: the harness verification
  loop timed out three times. The frozen protocol uses 600 seconds.
- A 2-repeat logreport pilot at 600 seconds produced 0/2 for this harness and
  2/2 for Pi. Diagnosis: the repair turn could replace a correct workspace with
  a worse one when reviewer tests were wrong. The agent now snapshots the
  workspace before repair and restores it when the tests still fail.
- After that fix, two verification-on samples and one verification-off sample
  all passed. This is a reliability improvement, not a superiority result.
- The pilot flipped the sign of the earlier +50 result. No superiority claim is
  made until the 5-repeat campaign completes.

## Next proof milestones

1. Five or more repeats per configuration with confidence intervals.
2. Twenty to fifty independent repository tasks.
3. Compare against at least one established harness and one frontier model.
4. Reproduce the search-time held-out gain on the independent corpus.
5. External replication of `scripts/prove_advantage.py` and the A/B runs.

## Baseline-vs-harness campaign (November 22, 2026)

Protocol: `scripts/eval_compare.py` runs every case through two
configurations. Baseline is the raw model plus the same tools with a minimal
tool loop and no harness layers. Harness is the full agent stack. Model for
every run: `hy4-flash-free` through the OpenCode Go endpoint. All artifacts
are under `runs/eval/` with the captured configuration in `config.json`.

### Internal smoke suite

`benchmarks/eval/cases/smoke.jsonl`, six deterministic cases, five repeats:

| Configuration | Mean pass rate |
| --- | --- |
| Baseline | 1.000 |
| Harness | 1.000 |

A tie at the ceiling: the smoke suite is too easy to discriminate. It remains
useful as a live smoke test. Measured harness overhead at equal accuracy:
about 1.6x wall time and about 5x prompt tokens (the review layers).

### BFCL v4 simple-python subset

Twenty entries taken in file order from the official BFCL v4
`BFCL_v4_simple_python.json` and paired with the matching `possible_answer`
ground truths. Converted by `meta_harness/evalbench/adapters.py`; the case
file is `benchmarks/eval/cases/bfcl_simple_python_20.jsonl`. The
authoritative numbers come from the official `bfcl-eval` 2026.3.23 checker
via `scripts/bfcl_official.py`.

Official scores, three repeats per configuration on `hy4-flash-free`:

| Configuration | Per-repeat accuracy | Mean |
| --- | --- | --- |
| Baseline | 0.500 / 0.600 / 0.600 | 0.567 |
| Harness (review auto) | 0.450 / 0.600 / 0.500 | 0.517 |

The local scorer originally reported +0.35 for the harness; that number is
retracted. The local scorer ignored call-count parity (BFCL simple tasks
expect exactly one call) and the official checker's expression
normalization, and it was too permissive. It now enforces count parity and
is documented as a conservative approximation; disagreement after the fix
is limited to math-expression normalization cases.

Official scores, one repeat on `deepseek-v4.1-flash`:

| Configuration | Accuracy |
| --- | --- |
| Baseline | 0.90 |
| Harness (review auto) | 0.90 |

The harness scored 0.35 before the external-function stub fix: the agent
executed benchmark functions, received tool errors, and the model retried
the call, doubling the recorded call count. The stub success result
(`meta_harness/tools.py`) removed the retry and restored parity.

### Pi head-to-head, headtohead corpus

`scripts/ab_pi.py`, `benchmarks/headtohead/manifest.json`, three or five
repeats per task, 600-second per-task timeout. Both agents on the same
model through the same OpenCode Go endpoint. Pi 0.73.1 via a custom
provider entry in `~/.pi/agent/models.json` that adds the required
`x-opencode-session` header.

| Model | Harness config | Harness | Pi | Delta |
| --- | --- | ---: | ---: | ---: |
| hy4-flash-free | review auto, 5 repeats | 0.714 | 0.943 | -0.229 |
| hy4-flash-free | review off, 5 repeats | 1.000 | 0.886 | +0.114 |
| deepseek-v4.1-flash | review auto (pre-fix), 3 repeats | 0.810 | 0.857 | -0.048 |
| deepseek-v4.1-flash | review off, 3 repeats | 0.905 | 0.810 | +0.095 |
| deepseek-v4.1-flash | review auto (rescue-only), 5 repeats | 0.857 | 0.857 | 0.000 |
| deepseek-v4.1-flash | review auto (code-review skip), 5 repeats | 0.886 | 0.857 | +0.029 |

The review-off harness beats Pi on both models. The review-on harness lost
on both models before the review fixes and is now positive on deepseek:
code-bearing answers skip the adversarial review entirely (its revisions
can no longer act on them), and codeless answers can still be rescued by a
reviewer revision. `merge_intervals` remains the harness's weakest task
(0.6-0.8 versus Pi 1.0); `word_wrap` is Pi's weakest (0.0-0.6). The
free-tier endpoint drifts across runs, so cross-run attribution is
limited; within each A/B run both agents shared the endpoint state. No
timeout was recorded in any run.

### Defects found and fixed during the campaign

1. `json_value` stripped every triple backtick from reviewer responses,
   corrupting code blocks inside `revised_answer` values.
2. Reviewer revisions could drop the original answer's code block.
3. External benchmark functions returned execution errors and caused
   double calls; they now return a stub success (see above).
4. The local tool-call scorer ignored call-count parity.
5. Review-driven revisions were net negative on code-bearing answers.
   The reviewer can no longer replace a code-bearing answer, and
   code-bearing answers skip the adversarial review call entirely, while
   codeless answers can still be rescued by a revision.

Each fix has an offline regression test.

### What this does and does not prove

Proven with measured repeats:

- The review-off harness beats Pi on the seven-task headtohead corpus at
  both model strengths (+0.114 and +0.095).
- After the review fixes, the default review-on harness beats Pi on
  deepseek (+0.029 at 5 repeats); before the fixes it lost on both models.
- On official BFCL scoring the harness achieves parity with the raw model
  on the 20-case subset; the earlier +0.35 local-scorer claim is retracted.

Not proven:

- The +0.10 head-to-head criterion with the default review-on
  configuration (currently +0.029 at 5 repeats).
- Any advantage on the full BFCL suite, GAIA, or a frontier model.
- Repeat stability of the BFCL parity result beyond three repeats.

The full campaign record is in `docs/evaluation-report.md`; reproduction
steps are in `docs/reproduction.md`.

