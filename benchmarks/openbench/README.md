# OpenBench candidate

This directory contains a declarative OpenBench manifest for SavrenAI. It
is a candidate adapter, not a vendored benchmark result. OpenBench holds the
model and task fixed, runs the harness in a disposable workspace, and lets
only `checker.sh` decide success.

## Install

```bash
pip install "git+https://github.com/minghinmatthewlam/openbench.git"
obench doctor --candidate benchmarks/openbench/savrenai.toml \
  --model deepseek-v4-flash
```

The manifest uses `python -m meta_harness.cli` from the active environment.
Install SavrenAI editable in that environment so the module resolves outside
the repository root.

## Run one smoke cell

```bash
set -a; source .env; set +a
obench legacy run \
  --task make-it-run \
  --candidate benchmarks/openbench/savrenai.toml \
  --model deepseek-v4-flash --trials 1 \
  --exec local --timeout 600 \
  --results-path runs/openbench-smoke/results.jsonl
```

## Run the core task set

```bash
obench legacy run \
  --task make-it-run,fix-failing-test,add-feature,make-ci-green \
  --candidate benchmarks/openbench/savrenai.toml \
  --model deepseek-v4-flash --trials 1 \
  --exec local --timeout 900 \
  --results-path runs/openbench-core/results.jsonl
```

Use `--exec docker` for isolation once the adapter passes a local smoke
cell. The container image must contain the SavrenAI environment and provider
key configuration.

## Run a terminal task

```bash
set -a; source .env; set +a
obench legacy run \
  --task terminal-bench/count-call-stack \
  --candidate benchmarks/openbench/savrenai.toml \
  --model deepseek-v4-flash --trials 1 \
  --tasks-dir /path/to/openbench/tasks-imported \
  --exec local --timeout 900 \
  --results-path runs/openbench-terminal/results.jsonl
```

Terminal-Bench tasks may require Node, NumPy, SciPy, or SQLite. Check the
task workspace and checker before scheduling a cell. Do not schedule tasks
with a `DROPPED.md`; OpenBench refuses them for a reason.

## Caveats

- The OpenCode Go endpoint is not routed through OpenBench's counting proxy,
  so the manifest declares `unmetered = true`. Reports must label the token
  basis as unmetered.
- The core tasks are small and may saturate. A perfect score is a plumbing
  result, not evidence of a global rank.
- Transcripts are local only. Run `python -m obench.scrub` before sharing.
- Results are not comparable across bundles or task sets.
