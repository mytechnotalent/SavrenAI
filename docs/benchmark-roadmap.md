# Benchmark Roadmap

Status: December 2, 2026. This page plans benchmark coverage. It makes no
result claims. Measured numbers stay in [evidence.md](evidence.md) and the
analysis stays in [evaluation-report.md](evaluation-report.md). The official
benchmark map and current standing are in
[official-benchmarks.md](official-benchmarks.md). The related
execution plan is [world-class-plan.md](world-class-plan.md) and the system
diagrams are in [ARCH.md](../ARCH.md).

## 1. What is measured today

| Suite | Location | Axis | Size |
| --- | --- | --- | --- |
| BFCL v4 simple-python | `benchmarks/eval/cases/bfcl_simple_python_20.jsonl` | single-turn function calling | 20 |
| BFCL v4 single-turn | `bfcl_eval` bundled data via `scripts/bfcl_campaign.py` | official AST and relevance function calling | 2,501 |
| Smoke | `benchmarks/eval/cases/smoke.jsonl` | deterministic tool and text cases | 6 |
| Head-to-head | `benchmarks/headtohead/` | single-file Python coding | 7 |
| Repo | `benchmarks/repo/` | multi-file Python coding | 4 |
| Independent | `benchmarks/independent/` | vendored real-project tasks | 5 |
| Held-out | `benchmarks/heldout/` | gate-2 selection | 8 |
| Validation | `benchmarks/validation/` | gate-1 selection | 8 |
| Hard | `benchmarks/hard/` | adversarial search splits | varies |
| Regression | `benchmarks/regression/` | pinned defect replay | varies |

The blind spots are concrete:

- No multi-turn policy or conversational state tracking.
- No prompt-injection or tool-hijack resistance.
- No agentic terminal or shell work.
- No measured non-Python language result yet; the Java and JavaScript
  single-turn splits are wired but not yet run in a citable campaign.
- No long-context retrieval or compaction pressure.
- No reliability, cost, or determinism metrics beyond elapsed time.

## 2. Selection rules

Every addition must satisfy all six rules.

1. It measures an axis no current suite measures.
2. It is free to run and reproducible offline. Model calls use the existing
   free endpoints.
3. The oracle is deterministic or an official checker. An LLM judge may
   supplement but can never be the only scorer.
4. It ships with an adapter, a pinned upstream version, and offline unit
   tests for the adapter and scorer.
5. It runs under the shared protocol in section 4 before it is cited.
6. Benchmark data never enters a search-time stage. Held-out rules apply.

Rule 3 is why prompt-injection benchmarks are attractive: AgentDojo grades
security and utility with deterministic checks, so the result does not depend
on a judge model that may drift.

## 3. Candidate benchmarks by tier

### Tier 1 - free, no Docker, days to wire

| Benchmark | Axis | Oracle | Wiring | Exit gate |
| --- | --- | --- | --- | --- |
| BFCL v4 single-turn splits | multiple, parallel, irrelevance, live, Java, JavaScript | official `bfcl-eval` entry checkers | `meta_harness/evalbench/bfcl.py` and `scripts/bfcl_campaign.py` | every split runs; local scorer agrees with official on a sample |
| AgentDojo | prompt injection and tool hijack | deterministic utility and security checks | new adapter and runner | utility under attack reported separately from clean utility |
| tau-bench / tau2-bench | multi-turn policy adherence with a simulated user | deterministic database and policy checks | new adapter with user-simulator client | pass^5 on at least one domain |
| EvalPlus (HumanEval+, MBPP+) | pure code synthesis | expanded unit tests | new adapter | harness not worse than baseline at 5 repeats |

BFCL is first because the adapter and official checker already exist. The
single-turn AST and relevance splits are wired; multi-turn and agentic
splits are deferred until the single-turn campaign is measured. The other
three benchmarks cover axes nothing else touches.

### Tier 2 - needs Docker

| Benchmark | Axis | Cost | Exit gate |
| --- | --- | --- | --- |
| Terminal-Bench | agentic shell work in containers | high | at least one full task subset, 5 repeats |
| Aider Polyglot | 225 exercises, 6 languages, edit-format handling | medium | per-language pass rate reported |
| SWE-bench Lite subset | repo-level issue fixing | high | 50-instance stratified subset, 5 repeats |
| MCP-Universe | real MCP server tool use | medium | at least one server family |

Docker is not running on this machine today (`colima` is stopped), while the
GitHub runners do provide it. Decision: deterministic adapter and gate tests
run in CI on every push; live model runs go through Colima locally, where
the keys and free endpoints already live. CI does not need model secrets.
The gate stays deterministic either way.

### Tier 3 - context and retrieval

| Benchmark | Axis | Why it matters |
| --- | --- | --- |
| RepoQA | long-context repository understanding | measures context selection, the code-graph use case |
| LongBench v2 | long-context multi-task | measures compaction policy |
| RULER | synthetic long-context recall | cheap stress test |
| CRUXEval | code execution reasoning | separates reasoning from editing |

Tier 3 is where the code-graph track in section 6 has to prove itself.

### In-repo suites - authored here, not vendored

| Suite | What it checks |
| --- | --- |
| Red team | sandbox escape, secret leakage, path traversal, held-out leakage |
| Reliability | crash-free rate, timeout rate, recovery after a failed turn |
| Overhead | p50 and p95 latency and tokens versus the baseline runner |
| Determinism | identical seed and inputs reproduce the recorded score |

These are not third-party benchmarks but they support the five criteria in
the world-class plan, and they can be built entirely offline.

## 4. Protocol for any cited result

A benchmark result is citable only when all of the following hold.

- **Pinned**: commit hash, model id, temperature, timeout, tool set, and
  prompt hash recorded in the run's `config.json`.
- **Paired**: baseline and harness run the same tasks in isolated
  workspaces through `meta_harness/evalbench/kernel.py`. Case suites use
  `BaselineRunner` and `HarnessRunner`; workspace suites use the scoped
  `WorkspaceRunner`; Pi comparisons go through `scripts/ab_pi.py`.
- **Repeated**: at least 5 repeats per task for a new claim. The BFCL spread
  on hy4-flash-free was 0.45 to 0.60 across identical configs, so a single
  run is not evidence.
- **Interval**: report mean, min, max, and a Wilson interval. The kernel
  writes them from `rate_stats` and `wilson_interval`.
- **Costed**: per-task elapsed seconds, prompt tokens, completion tokens.
- **Pre-registered**: state the hypothesis before the run. The kernel writes
  `hypothesis.md` from the registered `RunSpec`.
- **Retractable**: a wrong result is retracted in `evidence.md` with the same
  visibility as the original claim.

Hypothesis template:

```text
Benchmark: <name and version>
Axis: <single axis>
Hypothesis: <harness config> beats <baseline> by at least <delta>
Model: <id>   Repeats: <n>   Timeout: <s>
Measured by: <deterministic oracle or official checker>
Failure condition: <what would falsify the hypothesis>
```

Run layout, written by the kernel:

```text
runs/<run-id>/
  hypothesis.md
  config.json
  baseline.jsonl
  harness.jsonl
  summary.json
  checker-output.txt
```

Each baseline and harness record is appended and flushed to its JSONL
journal as soon as it completes. Rerunning the same command resumes the
missing `(task, repeat)` pairs instead of starting over. An artifact
directory pinned to a different model, repeat count, benchmark, or adapter
is rejected rather than mixed with the new run.

## 5. Adapter interface

The existing contract stays. New benchmarks convert into `Case` objects with
the fields in `meta_harness/evalbench/cases.py`: `id`, `kind`, `prompt`,
`expected`, `scorer`, `tools`, `schemas`.

Three rules for adapters:

1. Conversion is a pure function in `meta_harness/evalbench/adapters.py` or a
   sibling module. It takes upstream records and returns `Case` objects.
2. Any new scorer is added to `_SCORERS` in `cases.py` only when it is
   deterministic, and it ships with one passing and one failing fixture.
3. Workspace benchmarks implement the adapter contract in
   `meta_harness/evalbench/kernel.py`:

```text
prepare(task, workspace) -> Path       isolated workspace for one run
render_prompt(task) -> str             visible instructions only
grade(workspace, task, outcome) -> GradeResult
                                       deterministic oracle, no model calls
cleanup(workspace) -> None             release the scratch workspace
```

The kernel owns scratch directories, one per task run, and calls `cleanup`
even when the runner raises. `CaseAdapter` bridges existing case files;
`ManifestAdapter` bridges repo and independent manifests through
`score_workspace`. The runner side is a separate protocol so the same
adapter can be graded with a scripted runner in tests or a live model runner
in a campaign.

The adapter lives next to its suite under `benchmarks/<suite>/` and the
shared implementation stays in `meta_harness/evalbench/`. A benchmark with
no offline adapter test is not wired.

Run a campaign with:

```bash
python scripts/benchmark_campaign.py --cases benchmarks/smoke/cases.jsonl \
  --out runs/<id> --repeats 5 --hypothesis "<claim>" --axis "<axis>"
python scripts/benchmark_campaign.py --manifest benchmarks/repo/manifest.json \
  --out runs/<id> --repeats 5 --require-gate
```

`--require-gate` exits non-zero unless the run is citable, meets the
registered `--min-delta`, and stays under `--max-cost`.

### BFCL official runner

The BFCL adapter loads the split files bundled with `bfcl-eval`, converts
each entry to a `Case`, and grades every run with the benchmark's own
`_evaluate_single_ast_entry` or `_evaluate_single_relevance_entry`. Install
the optional checker with `pip install -e ".[bfcl]"`, or pass `--data-root`
when the data is already available.

```bash
python -m scripts.bfcl_campaign --categories simple_python --limit 20 \
  --repeats 5 --grade official --hypothesis "<claim>" --require-gate
python -m scripts.bfcl_campaign --categories python --limit 50 \
  --repeats 5 --grade official --out runs/bfcl-python
```

Named collections are `single_turn` (all 13 categories), `python` (all
Python categories), `live`, and `non_live`. A comma list such as
`simple_python,live_multiple,irrelevance` is also accepted. Supported
single-turn categories are `simple_python`, `simple_java`,
`simple_javascript`, `multiple`, `parallel`, `parallel_multiple`,
`irrelevance`, `live_simple`, `live_multiple`, `live_parallel`,
`live_parallel_multiple`, `live_irrelevance`, and `live_relevance`.

Tool calls are rendered back into the call syntax the official decoder
expects: Python literals for Python splits, lowercase booleans and object
literals for JavaScript, and lowercase booleans, arrays, and maps for Java.
The run records the split, checker, model, seed, timeout, and commit in
`config.json`.

Tool-kind harness cases validate every call against the advertised JSON
Schema before execution. A batch with one invalid call is rejected as a
whole, with one error result per call id, so the model can resubmit it
without a valid half-batch executing first.

One known upstream limitation is recorded rather than hidden: the pinned
`bfcl-eval` Java parser drops HashMap initializer bodies and leaves quotes on
string-array elements, so Java tasks whose arguments use those forms cannot
pass even with a correct call. Those tasks stay in the run and are scored as
failures by the official checker. Multi-turn and agentic BFCL categories are
not wired.

### OpenBench candidate

`benchmarks/openbench/savrenai.toml` is a declarative candidate for
OpenBench, a coding-agent harness benchmark that holds the model and task
fixed and lets only `checker.sh` decide success. Install `obench`, pass
`--candidate benchmarks/openbench/savrenai.toml`, and use `--exec local`
until the adapter passes a smoke cell.

```bash
pip install "git+https://github.com/minghinmatthewlam/openbench.git"
obench doctor --candidate benchmarks/openbench/savrenai.toml \
  --model deepseek-v4-flash
obench legacy run --task make-it-run \
  --candidate benchmarks/openbench/savrenai.toml \
  --model deepseek-v4-flash --trials 1 --exec local
```

The OpenCode Go endpoint is not routed through OpenBench's counting proxy,
so the manifest declares `unmetered = true`. Reports must label the token
basis. The core tasks are small and may saturate; a perfect core score is a
plumbing result, not a global rank. Terminal-Bench imports are the
differentiating tier and need Docker.

## 6. Graph engineering

"Graph engineering" covers two separate ideas here. Both must be measured
against the protocol, behind a flag, with a before and after.

### A. Workflow graph (highest leverage)

Replace the hard-coded stage sequence in `meta_harness/pipeline.py` with an
explicit typed graph: nodes, edges, serialized state, per-node checkpoint,
content-addressed outputs, and fan-out with a join.

What it buys:

- Replay from any node with recorded inputs, which directly supports the
  reproducibility criterion.
- Resume after a free-tier `429` or crash instead of losing the campaign.
- Topology as a search axis: review before versus after gate 1, reviewer
  vote over N drafts, dual adjudicators. This is the only major
  hyperparameter the search loop has never explored.
- Per-node cost and latency, which feeds the overhead criterion.

Exit gate: a recorded run replays to the same score bit-for-bit, and at
least one topology change is measured on a named benchmark with 5 repeats.

### B. Code graph (medium leverage, must earn its place)

Build an AST, import, and call graph with a test-to-symbol map and a SQLite
cache. Scope it to one job: given a task, rank files and symbols.

What it buys:

- Context selection, so repo tasks spend fewer tokens on irrelevant files.
- Blast-radius reporting for the reviewer.
- Duplicate-candidate detection and patch-conflict prediction.

Exit gate: RepoQA retrieval recall improves at equal or lower token cost, and
the repo corpus resolve rate does not regress.

### Guardrails

- The graph layer is off by default until it wins an A/B.
- A graph that adds metadata tokens can lower resolve rate. That is a
  measured outcome, not a surprise.
- No external graph framework. A few hundred stdlib lines, JSON or SQLite
  state, no service dependency.

## 7. Sequencing

| Phase | Work | Gate |
| --- | --- | --- |
| 0 | Protocol kernel: repeats, intervals, cost, pinned artifacts, adapters | Implemented; 5-repeat paired campaigns now write the full layout |
| 1 | BFCL full splits, AgentDojo, tau-bench, EvalPlus | three new axes measured, each with 5 repeats |
| 2 | Workflow graph with replay and fan-out | bit-for-bit replay; one topology result |
| 3 | Code graph against RepoQA and the repo corpus | recall up, resolve not down, tokens not up |
| 4 | Docker tier: Terminal-Bench, Aider Polyglot, SWE-bench Lite subset | at least two suites at 5 repeats |
| 5 | Red team, reliability, overhead, determinism | zero escapes; crash-free and overhead gates met |

Phase 0 is complete as infrastructure, not as a result. Phase 1 is in
progress: the BFCL single-turn adapter and official per-task checker are
implemented, and a 40-task, 5-repeat Ladder A sample is recorded in
`evidence.md` with a +0.200 paired delta. The OpenBench candidate solves 8/8
core tasks in one unmetered local trial and 4/7 imported Terminal-Bench
tasks. The full 2,501-task single-turn split has not been run yet.

## 8. Out of scope

- Paid benchmarks, paid models, or paid hosting.
- LLM-judge-only benchmarks with no deterministic anchor.
- A leaderboard claim from fewer than 5 repeats or from unpaired runs.
- Any benchmark whose data reaches the proposer, reviewer, or adjudicator.
- A general code-intelligence platform. The code graph stays task-scoped.

## 9. Decisions

These are locked. Reopen one only with a measured reason.

1. **Docker tier: split by purpose.** Deterministic adapter and gate tests
   run in CI on every push. Live model runs use Colima locally, because the
   keys and free endpoints live in `.env` and CI should not hold model
   secrets. Both paths run the same fail-closed gate code.
2. **tau-bench: scripted user first.** The first pass uses a scripted user
   so the run is deterministic and adds no second model. An LLM simulator
   comes later, behind `TAU_SIMULATOR=llm`, with a hard per-run token cap
   and a fixed temperature. The scripted result is the baseline for that
   comparison.
3. **SWE-bench Lite: stratified by repository.** Take 50 instances
   stratified by repo with a fixed, pre-registered seed. File order clusters
   by repository and overweights a few projects, and paired comparisons get
   noisy. Per-repo results are reported alongside the total.
4. **AgentDojo: pin `agentdojo==0.1.35`.** That is the latest tagged release
   as of December 2, 2026, and the package API is still beta. The adapter
   test asserts the pinned version. Re-pinning requires a recorded rerun of
   the previous suite so the change is attributable.
5. **Workflow graph: graph-native core, `SearchPipeline` kept as a facade.**
   Replace the internals of the iteration with nodes and edges, keep the
   constructor, `run(seed)`, `SearchResult`, and event emissions unchanged.
   An engine flag, `HARNESS_PIPELINE_ENGINE=linear|graph`, allows a paired
   A/B until replay parity passes, then the graph engine becomes the
   default.

## 10. Open questions

1. Which Terminal-Bench shell subset to run first if the full suite is
   slow: system administration, file surgery, or process control?
2. Whether MCP-Universe needs a dedicated server sandbox or can reuse the
   Docker gate.
3. How many repeats a benchmark needs before its result enters the README,
   as opposed to `evidence.md` only.

