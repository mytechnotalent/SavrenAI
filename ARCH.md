# Architecture

How SavrenAI is put together, in diagrams. This page describes the code as
it exists today, plus the two graph layers planned in
[benchmark-roadmap.md](docs/benchmark-roadmap.md). The official benchmark
map and current standing are in
[official-benchmarks.md](docs/official-benchmarks.md). Planned work is marked
**planned** and is not implemented.

- Answer mode: one user task through the agent and its review stack.
- Search mode: the adversarial loop that improves a harness.
- Evaluation: how both are measured.
- Release: how the desktop builds are produced.

## 1. System context

```mermaid
flowchart LR
    subgraph Clients
        GUI["Desktop GUI<br/>PySide6, three UI modes"]
        CLI["CLI and TUI<br/>python -m meta_harness"]
        API["Python API<br/>Agent.run(prompt)"]
        EVAL["Evaluation runners<br/>BaselineRunner and HarnessRunner"]
        LOOP["Search pipeline<br/>SearchPipeline.run(seed)"]
    end

    subgraph Core
        AGENT["Agent<br/>turn loop, compaction, repair"]
        REVIEW["Answer review stack<br/>ledger, invariants, requirements, reviewer"]
        TOOLS["ToolRegistry<br/>read, write, edit, patch, bash, web, browser"]
        SESSION["Session store<br/>JSONL trajectory"]
    end

    subgraph Boundaries
        SANDBOX["Bash sandbox<br/>bubblewrap or sandbox-exec"]
        DOCKER["DockerGate<br/>fail-closed, no network"]
        POLICY["URL policy and private path denylist"]
    end

    subgraph Providers
        OR["OpenRouter"]
        OC["OpenCode Go"]
        AN["Anthropic Messages"]
        OA["OpenAI-compatible<br/>local or remote"]
    end

    CLIENT["OpenRouterClient<br/>chat and complete"]

    GUI --> AGENT
    CLI --> AGENT
    API --> AGENT
    EVAL --> AGENT
    LOOP --> CLIENT
    AGENT --> CLIENT
    AGENT --> REVIEW
    AGENT --> TOOLS
    AGENT --> SESSION
    TOOLS --> SANDBOX
    TOOLS --> POLICY
    LOOP --> DOCKER
    CLIENT --> OR
    CLIENT --> OC
    CLIENT --> AN
    CLIENT --> OA
```

## 2. Component map

| Path | Responsibility |
| --- | --- |
| `meta_harness/agent.py` | Tool loop, context compaction, repair, review stack |
| `meta_harness/openrouter.py` | Provider selection and HTTP client |
| `meta_harness/chat_model.py` | `ChatModel` protocol used by the pipeline |
| `meta_harness/tools.py` | Tool schemas, registry, execution |
| `meta_harness/bash_sandbox.py` | OS-level confinement for `bash` |
| `meta_harness/sandbox.py` | Sandbox policy and backend selection |
| `meta_harness/url_policy.py` | Web fetch and browser URL rules |
| `meta_harness/session.py` | JSONL trajectory persistence |
| `meta_harness/pipeline.py` | Adversarial search loop |
| `meta_harness/evidence_graph.py` | Claim-to-artifact provenance check after gate 2 |
| `meta_harness/evalbench/kernel.py` | Adapter contract, paired campaign runner, citable artifacts |
| `meta_harness/evalbench/bfcl.py` | BFCL v4 single-turn loader, call serialization, official checker |
| `meta_harness/docker_gate.py` | Container gate, fail-closed |
| `meta_harness/evalbench/` | Baseline and harness runners, scorers, reports |
| `meta_harness/deliverables.py` | Requested-file and test-claim checks |
| `meta_harness/env.py` | `.env` loading |
| `gui/app.py` | Desktop chat window and research panel |
| `scripts/build_release.py` | Platform release archive builder |

## 3. Answer mode: request lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant A as Agent
    participant M as Model
    participant T as Tools
    participant R as Review stack
    participant S as Session

    U->>A: run(prompt)
    opt HARNESS_ADVERSARIAL_DRAFTS greater than 1
        A->>M: generate N drafts
        A->>M: pick one with adversarial.md
    end
    A->>S: append user message
    loop until final text or max_turns
        A->>A: compact context, maybe nudge
        A->>M: chat(messages, tool schemas)
        alt response has tool calls
            A->>T: execute each call
            T-->>A: result
            A->>S: append assistant and tool messages
        else response is final text
            A-->>A: leave the loop
        end
    end
    opt HARNESS_AUTO_VERIFY is on
        A->>T: run project tests
        alt tests fail
            A->>M: bounded repair loop
        end
    end
    opt HARNESS_ANSWER_TESTS is on
        A->>M: reviewer writes tests
        A->>T: run workspace tests
        opt tests fail
            A->>M: one repair turn
        end
    end
    opt review enabled and answer has no code block
        A->>R: ledger, invariants, requirements, answer review
        R-->>A: verdict and optional revision
    end
    A-->>U: final answer
```

Two rules matter here:

- Review is rescue-only for code. If the answer contains a code block it
  skips the adversarial reviewer entirely, because a reviewer revision can
  corrupt or drop code.
- Every stage is individually switchable through `HARNESS_*` variables, so
  the same code supports the full product and the minimal baseline.

## 4. Tool loop

```mermaid
flowchart TD
    START["run(prompt)"] --> INIT["begin run<br/>system prompt, tools, workspace"]
    INIT --> TURN{"turns left?"}
    TURN -- yes --> COMPACT["maybe compact context<br/>maybe nudge"]
    COMPACT --> CALL["model chat<br/>messages plus tool schemas"]
    CALL --> HAS{"tool calls?"}
    HAS -- yes --> EXEC["execute calls<br/>registry, sandbox, policy"]
    EXEC --> APPEND["append tool results"]
    APPEND --> TURN
    HAS -- no --> TEXT["final text"]
    TURN -- no --> FINALIZE["finalize<br/>two no-tool attempts"]
    FINALIZE --> TEXT
    TEXT --> VERIFY["auto verify and repair"]
    VERIFY --> REVIEW["answer review stack"]
    REVIEW --> DONE["return answer"]
```

## 5. Tool registry and safety

```mermaid
flowchart LR
    CALL["Tool call<br/>name, arguments"] --> REG{"registered?"}
    REG -- no --> STUB["explicit unsupported result"]
    REG -- yes --> ALLOW{"allowed by profile?"}
    ALLOW -- no --> DENY["denied result"]
    ALLOW -- yes --> PATH{"path inside workspace?"}
    PATH -- no --> DENY
    PATH -- yes --> PRIVATE{"private path or suffix?"}
    PRIVATE -- yes --> DENY
    PRIVATE -- no --> KIND{"tool kind"}
    KIND -- read --> FS["read, list, glob, grep, repo_map"]
    KIND -- write --> EDIT["write, edit, patch"]
    KIND -- bash --> SH["bash sandbox<br/>network off by default"]
    KIND -- web --> NET["URL policy<br/>fetch, search, browser"]
    FS --> RESULT["tool result appended"]
    EDIT --> RESULT
    SH --> RESULT
    NET --> RESULT
    STUB --> RESULT
    DENY --> RESULT
```

The bash sandbox fails closed. `HARNESS_BASH_SANDBOX=host` is an explicit,
unsafe opt-out. `HARNESS_BASH_NETWORK=1` re-enables network access.

## 6. Adversarial search loop

```mermaid
flowchart TD
    SEED["seed task"] --> PROP["proposer<br/>N candidates"]
    PROP --> FAN{"for each candidate"}
    FAN --> REV["adversarial reviewer<br/>blockers plus executable tests"]
    REV --> G1["gate 1<br/>search split, reviewer tests"]
    G1 --> PASS{"passed?"}
    PASS -- no --> LOG["record rejection"]
    PASS -- yes --> PARETO["Pareto survivors<br/>score and elapsed time"]
    PARETO --> ADJ["adjudicator<br/>select one"]
    ADJ --> G2["gate 2<br/>final manifest or final gate"]
    G2 --> EG["evidence graph<br/>claim to artifact check"]
    EG --> WIN{"better than incumbent?"}
    WIN -- yes --> RATCHET["new winner<br/>ratchet"]
    WIN -- no --> LOG
    LOG --> STOP{"stop rule hit?"}
    RATCHET --> STOP
    STOP -- no --> PROP
    STOP -- yes --> RESULT["SearchResult<br/>history, winner, stop reason"]
```

Stop rules: target score reached, iteration limit, cost limit, or plateau.

Gate rules:

| Gate | Input | Pass condition |
| --- | --- | --- |
| 1 | Candidate in an isolated workspace | Manifest or gate command passes, reviewer tests pass |
| 2 | Final manifest or final gate command | Final score meets threshold, deterministic on rerun |

Both gates fail closed. If no gate is configured, no candidate can win.

### 6.1 Evidence graph

Gate 2 answers "did it score higher". The evidence graph answers a different
question: "does the recorded evidence actually support that claim". It runs
after gate 2 and before the ratchet, so a candidate cannot displace the
incumbent on evidence that does not exist.

```mermaid
flowchart LR
    C["candidate<br/>proposal, score"]
    R1["reviewer tests"]
    G1["gate 1 record<br/>manifest hash, score, exit"]
    G2["gate 2 record<br/>reruns, differential"]
    A["candidate.json<br/>trajectory.jsonl"]
    C -->|claim| CL["claim nodes<br/>metric and value"]
    R1 -->|executes| CL
    G1 -->|supports| CL
    G2 -->|supports| CL
    A -->|provenance| CL
    CL --> RULES["deterministic rules<br/>no model call"]
    RULES --> V{"verdict"}
    V -->|verified| Y["eligible to ratchet"]
    V -->|unverified| U["logged, cannot ratchet"]
    V -->|contradicted| N["blocked"]
```

The node has no model call. Each rule is a deterministic comparison:

| Rule | Fails when |
| --- | --- |
| Claim resolution | A stated metric has no matching value in the run artifacts |
| Score provenance | The winning score has no gate record, or gate 2 reuses the gate 1 manifest or command |
| Rerun agreement | Gate 2 reruns disagree, or the gates disagree on pass/fail |
| Test activity | Reviewer tests fail, or only assert constants instead of the claimed behavior |
| Artifact reuse | A "new" winner carries the same artifact as an earlier winner, or a proposal duplicates a prior one |

Verdicts are three-state. `verified` may ratchet, `unverified` is recorded but
cannot ratchet, and `contradicted` is blocked outright. The mode is set with
`HARNESS_EVIDENCE_GRAPH=off|advisory|enforce`. `advisory` writes
`evidence.json` and emits events without blocking; `enforce` applies the
verdict to the ratchet.

Detailed findings stay in `evidence.json` and `candidate.json`. The proposer
receives only the verdict and a generic reason, because the check reads
gate 2 and, after search, held-out numbers. That keeps held-out results out
of search-time context.

## 7. Provider layer

```mermaid
flowchart LR
    ENV["HARNESS_PROVIDER"] --> PICK{"which provider?"}
    PICK -- openrouter --> URL1["chat/completions<br/>OpenAI shape"]
    PICK -- opencode --> URL2["chat/completions<br/>OpenAI shape"]
    PICK -- local --> URL3["chat/completions<br/>OpenAI shape"]
    PICK -- anthropic --> URL4["v1/messages<br/>Messages API"]
    URL4 --> TR1["translate request<br/>system, tool_use, tool_result"]
    TR1 --> SEND["HTTP with retries<br/>429 and 5xx backoff"]
    URL1 --> SEND
    URL2 --> SEND
    URL3 --> SEND
    SEND --> RESP{"response shape"}
    RESP -- Messages --> TR2["translate response<br/>text and tool_use blocks"]
    RESP -- OpenAI --> NORM["OpenAI-shaped message"]
    TR2 --> NORM
    NORM --> USAGE["record usage<br/>prompt, completion, cached"]
    USAGE --> OUT["Agent or pipeline"]
```

Provider settings:

| Provider | Key | Model | Base URL |
| --- | --- | --- | --- |
| `openrouter` | `OPENROUTER_API_KEY` | `OPENROUTER_MODEL` | `OPENROUTER_BASE_URL` |
| `opencode` | `OPENCODE_API_KEY` | `OPENCODE_MODEL` | `OPENCODE_BASE_URL` |
| `anthropic` | `ANTHROPIC_API_KEY` | `ANTHROPIC_MODEL` | `ANTHROPIC_BASE_URL` |
| `local` | `LOCAL_API_KEY` | `LOCAL_MODEL` | `LOCAL_BASE_URL` |

Base URLs accept a bare host, a path ending in `/v1`, or a full endpoint.

## 8. Evaluation pipeline

```mermaid
flowchart TD
    CORPUS["corpus<br/>JSONL cases or workspace manifest"] --> RUNNERS{"runner"}
    RUNNERS -- baseline --> B["BaselineRunner<br/>raw model, minimal loop"]
    RUNNERS -- harness --> H["HarnessRunner<br/>full validation stack"]
    B --> REC["scored records<br/>answer, calls, tokens, elapsed, error"]
    H --> REC
    REC --> SCORE["score_case<br/>contains, exact, regex, numeric, tool_call"]
    SCORE --> REPORT["report.compare<br/>repeat_stats, Wilson interval"]
    REPORT --> DOCS["evidence.md<br/>evaluation-report.md"]
    REC --> KERNEL["evalbench/kernel.py<br/>paired campaign and artifacts"]
    KERNEL --> BFCL["evalbench/bfcl.py<br/>official BFCL single-turn checker"]
    BFCL --> DOCS
    REC --> OFFICIAL["scripts/bfcl_official.py<br/>batch official checker"]
    OFFICIAL --> DOCS
```

Every record keeps enough detail to recompute the score offline without
calling the model again. `scripts/benchmark_campaign.py` drives the kernel
for case and workspace suites; `scripts/bfcl_campaign.py` drives it for the
BFCL single-turn splits and renders each tool call back into the Python,
Java, or JavaScript syntax the official decoder accepts.

## 9. Planned: workflow graph (Phase 2)

Not implemented. The current loop is a fixed call sequence in `pipeline.py`.
The planned engine makes each stage a node with typed edges, serialized
state, and a checkpoint per node.

```mermaid
flowchart TD
    IN["ingest<br/>seed and config"] --> P["propose<br/>fan out N"]
    P --> R["review<br/>fan out N"]
    R --> G1["gate 1<br/>fan out N"]
    G1 --> J["adjudicate<br/>join on Pareto"]
    J --> G2["gate 2"]
    G2 --> EG["evidence graph"]
    EG --> REC["record"]
    REC --> CP["checkpoint store<br/>content-addressed"]
    CP -.->|replay| P
    CP -.->|replay| G1
    CP -.->|replay| G2
    REC --> STOP{"stop rule"}
    STOP -- no --> P
    STOP -- yes --> OUT["result"]
```

What it buys: replay from any node, resume after a rate limit, parallel
candidates, and topology as a search hyperparameter. Exit gate: a recorded
run replays to the same score bit-for-bit.

## 10. Planned: code graph (Phase 3)

Not implemented. Task-scoped, not a general code intelligence platform.

```mermaid
flowchart LR
    TASK["task prompt"] --> RANK["rank files and symbols<br/>AST, imports, call edges"]
    RANK --> CTX["selected context<br/>fewer tokens"]
    CTX --> AGENT["agent"]
    AGENT --> BLAST["blast radius<br/>callers and tests"]
    BLAST --> REVIEW["reviewer"]
    REVIEW --> AGENT
    BLAST --> TESTS["suggested tests"]
    TESTS --> GATE["gate"]
```

Exit gate: RepoQA retrieval recall improves at equal or lower token cost, and
the repo corpus resolve rate does not regress.

## 11. Release pipeline

```mermaid
flowchart LR
    TAG["git tag v*"] --> CI["GitHub Actions"]
    CI --> WIN["windows-latest<br/>PyInstaller one-dir"]
    CI --> LIN["ubuntu-latest<br/>PyInstaller one-dir"]
    WIN --> REL["GitHub Release"]
    LIN --> REL
    MAC["Apple Silicon Mac<br/>python scripts/build_release.py"] --> UPL["gh release upload"]
    UPL --> REL
    REL --> DL["user downloads zip"]
    DL --> ENV["rename .env.example to .env<br/>set provider and key"]
    ENV --> RUN["launch app"]
```

Each archive ships `.env.example` next to the executable. The app reads
`.env` from its own directory, so no shell configuration is required.

## 12. Configuration map

| Layer | Variables |
| --- | --- |
| Provider | `HARNESS_PROVIDER`, `*_API_KEY`, `*_MODEL`, `*_BASE_URL` |
| Answer review | `HARNESS_ANSWER_REVIEW`, `HARNESS_REVIEW_TIMEOUT` |
| Deterministic checks | `HARNESS_ANSWER_LEDGER`, `HARNESS_ANSWER_INVARIANTS`, `HARNESS_REQUIREMENT_CHECK` |
| Search evidence | `HARNESS_EVIDENCE_GRAPH` |
| Drafts | `HARNESS_ADVERSARIAL_DRAFTS` |
| Repair and tests | `HARNESS_AUTO_VERIFY`, `HARNESS_ANSWER_TESTS`, `HARNESS_REPAIR_ATTEMPTS` |
| Context | `HARNESS_CONTEXT_CHARS`, `HARNESS_CONTEXT_KEEP`, `HARNESS_TOOL_OUTPUT_LIMIT` |
| Sandbox | `HARNESS_BASH_SANDBOX`, `HARNESS_BASH_NETWORK` |
| UI | `HARNESS_UI_MODE`, `HARNESS_VOICE_UI`, `HARNESS_WORKSPACE` |
| Evidence | `HARNESS_TRACE_LOG`, `HARNESS_REVIEW_LOG`, `HARNESS_USAGE_LOG` |

## 13. Reading order

1. `meta_harness/agent.py` - the answer path in section 3.
2. `meta_harness/tools.py` - section 5.
3. `meta_harness/pipeline.py` - section 6.
4. `meta_harness/evidence_graph.py` - section 6.1.
5. `meta_harness/openrouter.py` - section 7.
6. `meta_harness/evalbench/` - section 8.
7. `docs/official-benchmarks.md` - the official benchmark map and standing.
8. `docs/benchmark-roadmap.md` - sections 9 and 10.
