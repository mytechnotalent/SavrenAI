# Official Benchmarks

Status: December 2, 2026. This page is the map from SavrenAI to the public
benchmarks it is judged against. It separates what is stored in this
repository from what lives upstream, and it states the current standing
without claiming more than was measured.

The rule is simple: a score is official only when the benchmark's own data
and checker produced it. Internal corpora and self-authored tests are useful
for development, but they are not a leaderboard result.

## 1. Where the official benchmarks are

Only one official dataset is vendored here: a 20-case subset of BFCL v4
simple-python. Every other official benchmark is fetched from its upstream
project and pinned by version or commit in the run manifest.

| Benchmark | Official home | Axis | Local state |
| --- | --- | --- | --- |
| BFCL v4 | `ShishirPatil/gorilla`, `berkeley-function-call-leaderboard`; leaderboard at `gorilla.cs.berkeley.edu/leaderboard.html`; `bfcl-eval==2026.3.23` | Function calling, multi-turn, parallel, irrelevance, long context, agentic tool use | 20-case simple-python subset at `benchmarks/eval/cases/bfcl_simple_python_20.jsonl`; full single-turn data packaged with `bfcl-eval` and run through `scripts/bfcl_campaign.py`; multi-turn and agentic splits not wired |
| OpenBench | `minghinmatthewlam/openbench`; `openbench.run` | Coding-agent harness comparison with fixed model and task | Candidate manifest at `benchmarks/openbench/savrenai.toml`; 8/8 core tasks on one local trial |
| GAIA | `gaia-benchmark/GAIA` on Hugging Face; gated; leaderboard Space | General assistant tasks with tools and files | Not vendored, not run |
| GAIA2 / ARE | Meta and Hugging Face release; `are` framework | Actions in a simulated phone environment | Not vendored, not run |
| SWE-bench | `swe-bench/swe-bench`; `swebench.com`; Lite, Verified, Multimodal splits | Repository issue resolution | Not vendored; `benchmarks/repo/` is internal, not SWE-bench |
| tau2-bench | `sierra-research/tau2-bench` | Multi-turn policy adherence with dual control | Not vendored, not run |
| tau-bench | `sierra-research/tau-bench` | Airline and retail policy adherence | Not vendored, not run |
| AgentDojo | `ethz-spylab/agentdojo`; `agentdojo.spylab.ai` | Utility and prompt-injection security | Not vendored; pin `agentdojo==0.1.35` when wired |
| EvalPlus | `evalplus/evalplus` | HumanEval+ and MBPP+ code synthesis | Not vendored, not run |
| Terminal-Bench | `laude-institute/terminal-bench`; `tbench.ai` | Agentic shell work in containers | Not vendored, not run |
| Aider Polyglot | `Aider-AI/aider`; `aider.chat/docs/leaderboards` | 225 exercises across 6 languages | Not vendored, not run |
| MCP-Universe | `SalesforceAIResearch/MCP-Universe` | Real MCP server tool use | Not vendored, not run |
| RepoQA | EvalPlus project | Long-context code search | Not vendored, not run |
| LongBench v2 | `THUDM/LongBench` | Long-context multi-task | Not vendored, not run |
| RULER | `NVIDIA/RULER` | Synthetic long-context recall | Not vendored, not run |
| CRUXEval | `facebookresearch/cruxeval` | Code execution reasoning | Not vendored, not run |

Upstream URLs and dataset revisions move. The run manifest, not this table,
is the pinned source of record for a cited result.

## 2. Current standing

This is the honest scoreboard. It is not a leaderboard position.

| Benchmark | What we ran | Result | Status |
| --- | --- | --- | --- |
| BFCL v4 single-python | 20-case subset, official `bfcl-eval` | 0.517 vs 0.567 baseline on hy4-flash-free, 3 repeats; 0.90 vs 0.90 on deepseek-v4.1-flash, 1 repeat | Parity on a small subset; not comparable to the full leaderboard |
| BFCL v4 single-turn | 40-task sample (10 each from `simple_python`, `multiple`, `parallel`, `irrelevance`), official checker, 5 repeats, commit `f796d92` | Harness 0.890 vs baseline 0.690, paired delta +0.200 (16 wins, 0 losses, 24 ties); 3,686 harness prompt tokens per pass | Citable Ladder A sample; not a full-suite score |
| OpenBench core | 8 tasks, 1 trial, local, commit `dfb359d`, model `deepseek-v4.1-flash` | 8/8 (100%), Wilson [0.676, 1.000], mean wall 63.6s | Plumbing evidence; unmetered; core tier may saturate; not a global rank |
| OpenBench Terminal-Bench sample | `count-call-stack`, `gcode-to-text`, `db-wal-recovery`, `raman-fitting`, `extract-elf`, `schemelike-metacircular-eval`, `feal-differential-cryptanalysis`, 1 trial each, local | 4/7; `db-wal-recovery`, `raman-fitting`, `schemelike-metacircular-eval`, and `feal-differential-cryptanalysis` passed | Harder tier is substantially solvable and not saturated; not a rank |
| BFCL v4 full single-turn | 2,501-task AST and relevance splits wired through `scripts/bfcl_campaign.py` | No full 5-repeat campaign recorded yet | Runner ready; no citable full-suite score |
| Internal head-to-head | `benchmarks/headtohead/`, 7 tasks | Review off: +0.114 and +0.095 over Pi on two models; review on post-fix: +0.029 | Internal result, not an official benchmark |
| Internal repo corpus | `benchmarks/repo/`, 4 tasks | 4/4 with reviewer tests on; 3/4 with them off | Internal result, not SWE-bench |
| GAIA | None | None | Not run |
| SWE-bench Lite or Verified | None | None | Not run |
| tau2-bench | None | None | Not run |
| AgentDojo | None | None | Not run |
| EvalPlus | None | None | Not run |
| Terminal-Bench | 5 imported tasks through OpenBench, 1 trial each | 2/5 | Subset through OpenBench; not a full Terminal-Bench run |
| Aider Polyglot | None | None | Not run |
| MCP-Universe | None | None | Not run |
| RepoQA, LongBench v2, RULER, CRUXEval | None | None | Not run |

Bottom line: SavrenAI has no official leaderboard rank, no full official
suite result, and no independent reproduction. Any "#1" claim today would be
false. The measured evidence supports a narrower statement: on a 40-task
BFCL single-turn sample the harness beats its baseline by +0.200 paired, and
on the OpenBench core tier it solves 8/8 in one unmetered trial. The core
tier is small and may saturate, so it is plumbing evidence, not a rank.

## 3. What "#1 in the world" must mean

Leaderboards rank a model plus a harness, not a harness alone. With a $0
budget and free-tier models, two ladders have to be separated.

**Ladder A: equal-model harness ranking.** Fix the model, tasks, timeout, and
budget. Compare SavrenAI against other harnesses on the same model. This is
the fair claim and the one this project can win on engineering alone. The
target is first place on Ladder A for every benchmark where a paired harness
comparison is possible.

**Ladder B: absolute public leaderboard.** Submit the best system we can
build to the official board. The score is the system's score, and the model
must be named with it. A free model may cap the ceiling on GAIA, SWE-bench,
or Terminal-Bench; that is a measured constraint, not an excuse. The target
is to be competitive with the best harnesses using the strongest model we
can access at $0, and to publish the exact model and cost.

The internal success criterion remains the one in
[world-class-plan.md](world-class-plan.md): at least +10 points over the seed
harness on a held-out corpus, at least +10 points or 30 percent lower cost
against a named baseline, 99 percent crash-free, bit-for-bit replay, and zero
red-team escapes.

## 4. Architecture for the top

The harness wins by spending test-time compute well, not by adding prompt
text. Five layers, in dependency order.

### 4.1 Benchmark kernel

One adapter contract for every official suite, and one runner that produces
citable artifacts. Implemented in `meta_harness/evalbench/kernel.py` with
offline tests in `tests/test_benchmark_kernel.py`.

```text
BenchmarkAdapter
  prepare(task, workspace) -> Path
  render_prompt(task) -> str
  grade(workspace, task, outcome) -> GradeResult
  cleanup(workspace) -> None

CampaignRunner
  run(task, workspace, prompt) -> TaskOutcome

run_campaign(adapter, tasks, baseline, harness, spec, out)
  paired baseline and harness runs
  N repeats, fixed seed, fixed timeout
  deterministic oracle, or an official checker via the adapter
  mean, min, max, Wilson interval, cost, paired wins/losses/ties
  runs/<id>/hypothesis.md, config.json, baseline.jsonl,
  harness.jsonl, summary.json, checker-output.txt
```

`CaseAdapter` wraps existing case files; `ManifestAdapter` wraps repo and
independent manifests through `score_workspace`; `CaseRunner` and
`WorkspaceRunner` adapt the two runner families. The CLI is
`scripts/benchmark_campaign.py --cases ...` or `--manifest ...` with
`--require-gate`.

The kernel must be able to run a suite without the search pipeline, because a
benchmark result is a property of the answer path. It also must be able to
call the official checker rather than a local approximation. `BFCLAdapter`
and `scripts/bfcl_campaign.py` now call the official single-turn checker,
and the first 20-task, 5-repeat Ladder A sample is recorded. Campaigns
journal every record and resume missing task repeats after a crash, and
tool-kind cases validate their calls against the advertised schema before
execution. No full official suite has produced a citable campaign yet, and
the 20-case BFCL subset above predates the kernel. It is not a substitute
for a full-split run.

### 4.2 Workflow graph

Still planned, not implemented. The search pipeline will become a typed graph
with fan-out and fan-in. This is where test-time compute is spent and where a
topology can beat a fixed sequence.

```mermaid
flowchart LR
    S[Seed] --> P[Propose fan-out]
    P --> R1[Review 1]
    P --> R2[Review 2]
    P --> RN[Review N]
    R1 --> G1[Gate 1]
    R2 --> G1
    RN --> G1
    G1 --> J[Adjudicator join]
    J --> G2[Gate 2 fan-out]
    G2 --> E[Evidence graph]
    E --> W[Winner ratchet]
    W -->|next iteration| P
```

Contract:

- `Node` has typed input and output, a budget, and a recorded artifact.
- The scheduler runs independent nodes concurrently with bounded parallelism.
- Every node checkpoints its inputs and outputs, so a run can resume after a
  rate limit or a crash.
- Join policies are explicit: highest score, vote, consensus, verifier, or
  Pareto front.
- Replay from any node produces the same state and the same score.
- `HARNESS_PIPELINE_ENGINE=linear|graph` keeps the current engine for a
  paired A/B until replay parity passes.

Fan-out is not free. Every extra candidate multiplies model calls, so the
graph must record cost per branch and the join must be allowed to stop early.

### 4.3 Verification and evidence

The evidence graph implemented in `meta_harness/evidence_graph.py` is the
trust layer. It resolves claims to recorded artifacts and refuses to ratchet
a winner that is not verified in `enforce` mode. The benchmark kernel extends
the same idea to official runs:

- every score in a report maps to a checker output file;
- every cited task maps to a pinned dataset record;
- every rerun is recorded, and disagreement blocks a claim;
- every artifact hash is stored next to the score.

This is the main defense against the failure mode that matters most: a
plausible report that nobody can reproduce.

### 4.4 Context and code graph

Repo benchmarks are won or lost on context selection. The code graph stays
task-scoped:

- AST, import, call, and test-to-symbol edges;
- rank files and symbols for a task;
- report blast radius to the reviewer;
- detect duplicate or conflicting patches.

Exit gate: RepoQA retrieval recall improves at equal or lower token cost, and
the repo corpus resolve rate does not regress. If the graph costs more tokens
than it saves, it stays off.

### 4.5 Meta-search

Search over harness configuration, not only candidate solutions: prompts,
tool subsets, context policy, compaction, stop rules, topology, and model
routing. Keep a Pareto archive over score, cost, and latency. Every search
run uses a held-out split that no proposer, reviewer, adjudicator, or summary
can see.

The search loop is the differentiator. A fixed harness can be copied; a
harness that proposes, tests, and verifies its own changes is harder to
match. But the search loop only helps if the benchmark kernel is honest
enough to detect when a change is not real.

## 5. Execution order

The order is chosen so that no phase produces numbers that cannot be
defended.

| Phase | Work | Exit gate |
| --- | --- | --- |
| 0 | Freeze the protocol: repeats, intervals, cost, pinned artifacts | Implemented in the kernel; 5-repeat paired campaigns with intervals |
| 1 | Official BFCL full splits, AgentDojo, EvalPlus, tau2 with a scripted user | Three new axes measured at 5 repeats |
| 2 | Workflow graph with fan-out, fan-in, checkpoint, and replay | Bit-for-bit replay and one topology win |
| 3 | Code graph against RepoQA and the repo corpus | Recall up, resolve not down, tokens not up |
| 4 | Docker tier: SWE-bench Lite 50, Terminal-Bench subset, Aider Polyglot | At least two suites at 5 repeats |
| 5 | Red team, reliability, overhead, determinism | Zero escapes, 99 percent crash-free, overhead gate |
| 6 | Official submissions and independent reproduction | A third party reruns the headline result |

Phase 0 is a prerequisite. Phase 1 is the first point where the project has
an official benchmark result instead of an internal one. Phase 2 is the
highest-leverage engineering change after that, because fan-out and fan-in
raise the ceiling on every suite at once.

## 6. Non-claims

Until the record changes, these remain false:

- SavrenAI is number one on any official leaderboard.
- SavrenAI has run the full BFCL suite, GAIA, SWE-bench, tau2-bench,
  AgentDojo, EvalPlus, Terminal-Bench, Aider Polyglot, or MCP-Universe.
- A local score is an official score.
- A single run is evidence.
- A free-tier model result generalizes to a frontier model.
- An internal corpus is an independent benchmark.

The evidence page is the source of truth for what has been measured:
[evidence.md](evidence.md). The benchmark plan is
[benchmark-roadmap.md](benchmark-roadmap.md). This page is the map between
them.
