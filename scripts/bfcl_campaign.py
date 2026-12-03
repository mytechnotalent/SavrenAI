"""Run official BFCL v4 single-turn splits through the benchmark kernel."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meta_harness.evalbench import bfcl  # noqa: E402
from meta_harness.evalbench.kernel import run_campaign  # noqa: E402
from scripts.benchmark_campaign import _case_runners  # noqa: E402
from scripts.benchmark_campaign import _default_out  # noqa: E402
from scripts.benchmark_campaign import _live_client  # noqa: E402
from scripts.benchmark_campaign import _print_summary  # noqa: E402
from scripts.benchmark_campaign import _spec  # noqa: E402
from scripts.benchmark_campaign import _status  # noqa: E402


def main(argv=None, client=None) -> int:
    """Run the BFCL campaign CLI and write protocol artifacts.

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
        print(f"bfcl campaign failed: {exc}")
        return 1


def parse_args(argv):
    """Parse BFCL campaign arguments.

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
    _add_split(parser)
    _add_run(parser)
    _add_gate(parser)
    return parser.parse_args(argv)


_GRADES = ("official", "local")


def _add_split(parser: argparse.ArgumentParser) -> None:
    """Register split and checker options.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        Parser being configured.

    Returns
    -------
    None
        Options are registered.
    """
    _add_categories(parser)
    _add_grade(parser)


def _add_categories(parser: argparse.ArgumentParser) -> None:
    """Register split, limit, and data-root options.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        Parser being configured.

    Returns
    -------
    None
        Options are registered.
    """
    parser.add_argument(
        "--categories", default="single_turn", help="split set"
    )
    parser.add_argument("--limit", type=int, default=0, help="per category")
    parser.add_argument("--data-root", default="", help="data dir")


def _add_grade(parser: argparse.ArgumentParser) -> None:
    """Register the grading-backend option.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        Parser being configured.

    Returns
    -------
    None
        The option is registered.
    """
    parser.add_argument("--grade", choices=_GRADES, default=_GRADES[0])


def _add_run(parser: argparse.ArgumentParser) -> None:
    """Register model, repeat, and agent options.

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
    parser.add_argument("--out", default="", help="artifact directory")
    parser.add_argument("--seed", type=int, default=0, help="fixed seed")
    parser.add_argument("--timeout", type=float, default=600.0, help="seconds")
    parser.add_argument("--max-turns", type=int, default=8, help="tool turns")
    parser.add_argument("--web", action="store_true", help="web tools")


def _add_gate(parser: argparse.ArgumentParser) -> None:
    """Register hypothesis and exit-gate options.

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
    parser.add_argument("--min-delta", type=float, default=0.0, help="delta")
    parser.add_argument("--max-cost", type=float, default=None, help="cap")
    parser.add_argument("--require-gate", action="store_true", help="gate")


def _run(args, client) -> int:
    """Execute one BFCL campaign and report its summary.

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
    _prepare(args)
    model = _live_client(args) if client is None else client
    baseline, harness = _case_runners(args, model)
    summary = _campaign(args, model, baseline, harness)
    _print_summary(summary, args)
    return _status(summary, args)


def _prepare(args) -> None:
    """Fill pinned benchmark defaults on parsed arguments.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments, mutated in place.

    Returns
    -------
    None
        The defaults are applied.
    """
    args.out = args.out or _default_out()
    args.benchmark = "bfcl"
    args.version = "v4"


def _campaign(args, client, baseline, harness) -> dict:
    """Load the split and run the paired campaign.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    client : Any
        Model client.
    baseline : Any
        Baseline runner.
    harness : Any
        Harness runner.

    Returns
    -------
    dict
        Campaign summary.
    """
    categories = bfcl.resolve_categories(args.categories)
    tasks = bfcl.load_tasks(categories, args.data_root or None, args.limit)
    adapter = bfcl.BFCLAdapter(categories, _checker(args.grade))
    return run_campaign(
        adapter, tasks, baseline, harness, _spec(args), args.out
    )


def _checker(mode: str):
    """Select the local or official per-task checker.

    Parameters
    ----------
    mode : str
        Either ``official`` or ``local``.

    Returns
    -------
    callable
        Chosen checker.
    """
    if mode == "local":
        return bfcl.local_grade
    bfcl.ensure_checker()
    return bfcl.official_grade


if __name__ == "__main__":
    raise SystemExit(main())
