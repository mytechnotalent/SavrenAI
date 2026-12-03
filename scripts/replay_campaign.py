"""Verify that a campaign summary replays from its recorded journals."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meta_harness.evalbench.replay import summary_mismatches  # noqa: E402


def main(argv=None) -> int:
    """Replay one campaign and report mismatches.

    Parameters
    ----------
    argv : list of str or None
        Command line arguments.

    Returns
    -------
    int
        Zero when the summary replays exactly, one otherwise.
    """
    args = parse_args(argv)
    issues = summary_mismatches(args.run_dir)
    return _report(issues)


def _report(issues: list[str]) -> int:
    """Print a replay verdict.

    Parameters
    ----------
    issues : list[str]
        Mismatch list.

    Returns
    -------
    int
        Zero when the list is empty, one otherwise.
    """
    if not issues:
        print("ok")
        return 0
    print("mismatch")
    for issue in issues:
        print(issue)
    return 1


def parse_args(argv):
    """Parse replay arguments.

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
    parser.add_argument("run_dir", help="campaign artifact directory")
    return parser.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(main())
