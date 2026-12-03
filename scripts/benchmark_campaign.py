"""Run a benchmark campaign with the citable protocol artifacts."""

from __future__ import annotations

import argparse
import os
import subprocess
import time
from functools import partial

from meta_harness.env import load_env
from meta_harness.evalbench.baseline import BaselineRunner
from meta_harness.evalbench.cases import load_cases
from meta_harness.evalbench.harness_run import HarnessRunner
from meta_harness.evalbench.kernel import BASELINE_FLAGS
from meta_harness.evalbench.kernel import CaseAdapter
from meta_harness.evalbench.kernel import CaseRunner
from meta_harness.evalbench.kernel import ManifestAdapter
from meta_harness.evalbench.kernel import RunSpec
from meta_harness.evalbench.kernel import WorkspaceRunner
from meta_harness.evalbench.kernel import exit_gate
from meta_harness.evalbench.kernel import load_manifest_tasks
from meta_harness.evalbench.kernel import run_campaign
from meta_harness.openrouter import OpenRouterClient
from scripts.eval_compare import ENV_FLAGS


def main(argv=None, client=None) -> int:
    """Run the campaign CLI and emit protocol artifacts.

    Parameters
    ----------
    argv : list of str or None
        Command line arguments.
    client : Any or None
        Optional model client override for tests.

    Returns
    -------
    int
        Exit status, zero on success or a passing required gate.
    """
    args = parse_args(argv)
    try:
        return _run(args, client)
    except Exception as exc:
        print(f"campaign failed: {exc}")
        return 1


def parse_args(argv):
    """Parse campaign CLI arguments.

    Parameters
    ----------
    argv : list of str or None
        Command line arguments.

    Returns
    -------
    argparse.Namespace
        Parsed arguments.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    _add_arguments(parser)
    args = parser.parse_args(argv)
    if bool(args.cases) == bool(args.manifest):
        parser.error("exactly one of --cases or --manifest is required")
    return args


def _add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register campaign options.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        Parser being configured.

    Returns
    -------
    None
        Options are registered.
    """
    _add_io(parser)
    _add_bench(parser)
    _add_agent(parser)
    _add_gate(parser)


def _add_io(parser: argparse.ArgumentParser) -> None:
    """Register input and output options.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        Parser being configured.

    Returns
    -------
    None
        Options are registered.
    """
    parser.add_argument("--cases", help="json/jsonl case file")
    parser.add_argument("--manifest", help="workspace manifest JSON file")
    parser.add_argument("--out", default="", help="artifact directory")


def _add_bench(parser: argparse.ArgumentParser) -> None:
    """Register benchmark and repeat options.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        Parser being configured.

    Returns
    -------
    None
        Options are registered.
    """
    parser.add_argument("--repeats", type=int, default=5, help="runs/config")
    parser.add_argument("--model", default="", help="model override")
    parser.add_argument("--benchmark", default="", help="benchmark name")
    parser.add_argument("--version", default="1", help="benchmark version")
    parser.add_argument("--seed", type=int, default=0, help="fixed seed")
    parser.add_argument("--timeout", type=float, default=600.0, help="seconds")


def _add_agent(parser: argparse.ArgumentParser) -> None:
    """Register hypothesis and agent options.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        Parser being configured.

    Returns
    -------
    None
        Options are registered.
    """
    parser.add_argument("--hypothesis", default="", help="registered claim")
    parser.add_argument("--axis", default="", help="measured axis")
    parser.add_argument("--commit", default="", help="pinned commit")
    parser.add_argument("--max-turns", type=int, default=8, help="tool turns")
    parser.add_argument("--web", action="store_true", help="web tools")


def _add_gate(parser: argparse.ArgumentParser) -> None:
    """Register exit-gate options.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        Parser being configured.

    Returns
    -------
    None
        Options are registered.
    """
    parser.add_argument("--min-delta", type=float, default=0.0, help="delta")
    parser.add_argument("--max-cost", type=float, default=None, help="cap")
    parser.add_argument("--require-gate", action="store_true", help="gate")


def _run(args, client) -> int:
    """Execute one campaign and report its summary.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    client : Any or None
        Optional model client override.

    Returns
    -------
    int
        Exit status.
    """
    args.out = args.out or _default_out()
    model = _live_client(args) if client is None else client
    adapter, tasks = _suite(args)
    summary = _campaign(args, adapter, tasks, model)
    _print_summary(summary, args)
    return _status(summary, args)


def _suite(args):
    """Load the case or workspace suite selected on the command line.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.

    Returns
    -------
    tuple
        Adapter and suite tasks.
    """
    if args.manifest:
        tasks = load_manifest_tasks(args.manifest)
        return ManifestAdapter(), tasks
    cases = load_cases(args.cases)
    return CaseAdapter(cases), cases


def _live_client(args):
    """Build a live client after loading the environment file.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.

    Returns
    -------
    OpenRouterClient
        Configured model client.
    """
    load_env()
    return OpenRouterClient(model=args.model or None)


def _campaign(args, adapter, tasks, client) -> dict:
    """Run the paired campaign through the kernel.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    adapter : Any
        Suite adapter.
    tasks : list
        Suite tasks.
    client : Any
        Model client.

    Returns
    -------
    dict
        Campaign summary.
    """
    baseline, harness = _runners(args, client)
    spec = _spec(args)
    return run_campaign(adapter, tasks, baseline, harness, spec, args.out)


def _runners(args, client):
    """Build the paired runners for the selected suite.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    client : Any
        Model client.

    Returns
    -------
    tuple
        Baseline and harness runners.
    """
    if args.manifest:
        return _workspace_runners(args, client)
    return _case_runners(args, client)


def _case_runners(args, client):
    """Build case runners that are rooted at each scratch workspace.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    client : Any
        Model client.

    Returns
    -------
    tuple
        Baseline and harness case runners.
    """
    baseline = partial(BaselineRunner, client, max_turns=args.max_turns)
    harness = partial(
        HarnessRunner,
        client,
        max_turns=args.max_turns,
        web_enabled=args.web,
    )
    return CaseRunner(baseline), CaseRunner(harness)


def _workspace_runners(args, client):
    """Build the paired workspace agent runners.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    client : Any
        Model client.

    Returns
    -------
    tuple
        Baseline and harness workspace runners.
    """
    baseline = WorkspaceRunner(
        client, args.max_turns, BASELINE_FLAGS, args.web
    )
    harness = WorkspaceRunner(client, args.max_turns, None, args.web)
    return baseline, harness


def _spec(args) -> RunSpec:
    """Build the protocol specification for a campaign.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.

    Returns
    -------
    RunSpec
        Protocol inputs.
    """
    name = args.benchmark or ("manifest" if args.manifest else "evalbench")
    payload = {"benchmark": name, "version": args.version}
    payload.update(_spec_runtime(args))
    return RunSpec(**payload)


def _spec_runtime(args) -> dict:
    """Collect the runtime fields of a specification.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.

    Returns
    -------
    dict
        Model, repeat, seed, timeout, commit, and flags.
    """
    payload = {"model": args.model or "auto", "repeats": args.repeats}
    payload.update(_spec_window(args))
    return payload


def _spec_window(args) -> dict:
    """Collect the pinned window and hypothesis fields.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.

    Returns
    -------
    dict
        Seed, timeout, commit, hypothesis, and flags.
    """
    return {
        "seed": args.seed,
        "timeout": args.timeout,
        "commit": args.commit or _commit(),
        "hypothesis": args.hypothesis,
        "flags": _flags(args.axis),
    }


def _flags(axis: str) -> dict:
    """Collect environment flags plus the measured axis.

    Parameters
    ----------
    axis : str
        Axis label for the hypothesis.

    Returns
    -------
    dict
        Flag name to value.
    """
    flags = {name: os.environ.get(name, "") for name in ENV_FLAGS}
    flags["axis"] = axis or "unspecified"
    return flags


def _commit() -> str:
    """Return the current repository commit when available.

    Parameters
    ----------
    None

    Returns
    -------
    str
        Commit hash, or empty outside a repository.
    """
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True
        )
    except OSError:
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def _status(summary, args) -> int:
    """Apply the optional required gate to a summary.

    Parameters
    ----------
    summary : dict
        Campaign summary.
    args : argparse.Namespace
        Parsed arguments.

    Returns
    -------
    int
        Zero when the gate is not required or passes.
    """
    gate = exit_gate(summary, args.min_delta, args.max_cost)
    if args.require_gate and not gate["passed"]:
        return 1
    return 0


def _print_summary(summary, args) -> None:
    """Print the campaign rate, delta, and artifact directory.

    Parameters
    ----------
    summary : dict
        Campaign summary.
    args : argparse.Namespace
        Parsed arguments.

    Returns
    -------
    None
        The summary is printed.
    """
    base = summary["baseline"]["mean"]
    ring = summary["harness"]["mean"]
    delta = summary["paired"]["mean"]
    print(f"baseline={base:.3f} harness={ring:.3f} delta={delta:+.3f}")
    print(f"citable={summary['citable']} out={args.out}")


def _default_out() -> str:
    """Return a timestamped default artifact directory.

    Parameters
    ----------
    None

    Returns
    -------
    str
        Directory path.
    """
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return f"runs/campaign-{stamp}"


if __name__ == "__main__":
    raise SystemExit(main())
