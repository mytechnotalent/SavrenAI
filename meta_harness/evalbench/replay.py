"""Recompute campaign rates from the recorded JSONL journals."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from meta_harness.evalbench.kernel import paired_delta
from meta_harness.evalbench.kernel import rate_stats


def replay_rates(run_dir: Path | str) -> dict[str, Any]:
    """Recompute baseline, harness, and paired rates.

    Parameters
    ----------
    run_dir : pathlib.Path or str
        Campaign artifact directory.

    Returns
    -------
    dict[str, Any]
        Replayed rate payload.
    """
    target = Path(run_dir)
    baseline = read_records(target / "baseline.jsonl")
    harness = read_records(target / "harness.jsonl")
    return {
        "baseline": rate_stats(baseline),
        "harness": rate_stats(harness),
        "paired": paired_delta(baseline, harness),
    }


def read_records(path: Path) -> list[dict[str, Any]]:
    """Read one JSONL campaign journal.

    Parameters
    ----------
    path : pathlib.Path
        Journal path.

    Returns
    -------
    list[dict[str, Any]]
        Parsed records.
    """
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def summary_mismatches(run_dir: Path | str) -> list[str]:
    """Return differences between a summary and its journals.

    Parameters
    ----------
    run_dir : pathlib.Path or str
        Campaign artifact directory.

    Returns
    -------
    list[str]
        Differences, empty when the summary replays exactly.
    """
    target = Path(run_dir)
    expected = _read_json(target / "summary.json")
    replayed = replay_rates(target)
    issues: list[str] = []
    for key, value in replayed.items():
        _compare(key, expected.get(key), value, issues)
    return issues


def _read_json(path: Path) -> dict[str, Any]:
    """Read one JSON artifact.

    Parameters
    ----------
    path : pathlib.Path
        Artifact path.

    Returns
    -------
    dict[str, Any]
        Parsed payload.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def _compare(path: str, expected: Any, actual: Any, issues: list[str]) -> None:
    """Compare one summary value with its replay.

    Parameters
    ----------
    path : str
        Dotted field path.
    expected : Any
        Recorded value.
    actual : Any
        Replayed value.
    issues : list[str]
        Mismatch list mutated in place.

    Returns
    -------
    None
        Differences are appended to ``issues``.
    """
    if isinstance(expected, dict) and isinstance(actual, dict):
        _compare_mapping(path, expected, actual, issues)
    elif _differs(expected, actual):
        issues.append(f"{path}: expected {expected}, replayed {actual}")


def _compare_mapping(
    path: str,
    expected: dict[str, Any],
    actual: dict[str, Any],
    issues: list[str],
) -> None:
    """Compare every replayed field in a mapping.

    Parameters
    ----------
    path : str
        Dotted field path.
    expected : dict[str, Any]
        Recorded mapping.
    actual : dict[str, Any]
        Replayed mapping.
    issues : list[str]
        Mismatch list mutated in place.

    Returns
    -------
    None
        Differences are appended to ``issues``.
    """
    for key, value in actual.items():
        _compare(f"{path}.{key}", expected.get(key), value, issues)


def _differs(expected: Any, actual: Any) -> bool:
    """Report whether two values differ beyond float tolerance.

    Parameters
    ----------
    expected : Any
        Recorded value.
    actual : Any
        Replayed value.

    Returns
    -------
    bool
        Whether the values differ.
    """
    if isinstance(expected, float) and isinstance(actual, (int, float)):
        return abs(expected - actual) > 1e-9
    return expected != actual
