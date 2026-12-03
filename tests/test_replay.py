"""Offline tests for campaign summary replay."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from meta_harness.evalbench.kernel import RunSpec
from meta_harness.evalbench.kernel import build_summary
from meta_harness.evalbench.replay import summary_mismatches
from scripts.replay_campaign import main


def _record(task_id: str, passed: bool) -> dict:
    """Build one completed run record.

    Parameters
    ----------
    task_id : str
        Task identifier.
    passed : bool
        Pass outcome.

    Returns
    -------
    dict
        Minimal record accepted by the rate functions.
    """
    return {"task_id": task_id, "repeat": 1, "passed": passed}


def _write_run(directory: str) -> Path:
    """Write one complete synthetic campaign.

    Parameters
    ----------
    directory : str
        Temporary directory.

    Returns
    -------
    pathlib.Path
        Artifact directory.
    """
    target = Path(directory) / "run"
    target.mkdir()
    baseline = [_record("a", True), _record("b", False)]
    harness = [_record("a", True), _record("b", True)]
    _write_bundle(target, baseline, harness)
    return target


def _write_bundle(
    target: Path, baseline: list[dict], harness: list[dict]
) -> None:
    """Write the summary and both journals.

    Parameters
    ----------
    target : pathlib.Path
        Artifact directory.
    baseline : list[dict]
        Baseline records.
    harness : list[dict]
        Harness records.

    Returns
    -------
    None
        The three files are written.
    """
    spec = RunSpec("demo", "1", "fake", repeats=1, hypothesis="h")
    summary = build_summary(spec, baseline, harness)
    _write_lines(target / "baseline.jsonl", baseline)
    _write_lines(target / "harness.jsonl", harness)
    (target / "summary.json").write_text(json.dumps(summary))


def _write_lines(path: Path, records: list[dict]) -> None:
    """Write records as JSONL.

    Parameters
    ----------
    path : pathlib.Path
        Destination.
    records : list[dict]
        Records to write.

    Returns
    -------
    None
        The file is written.
    """
    lines = [json.dumps(record) for record in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class ReplayTests(unittest.TestCase):
    """Verify summaries replay from their journals."""

    def test_matching_summary_replays(self) -> None:
        """A generated summary has no mismatches.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The mismatch list is empty.
        """
        with tempfile.TemporaryDirectory() as directory:
            target = _write_run(directory)
            issues = summary_mismatches(target)
        self.assertEqual(issues, [])

    def test_changed_rate_is_reported(self) -> None:
        """A changed summary rate is a mismatch.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The issue names the harness mean.
        """
        with tempfile.TemporaryDirectory() as directory:
            target = _write_run(directory)
            path = target / "summary.json"
            summary = json.loads(path.read_text())
            summary["harness"]["mean"] = 0.0
            path.write_text(json.dumps(summary))
            issues = summary_mismatches(target)
        self.assertIn("harness.mean", issues[0])

    def test_cli_exit_status(self) -> None:
        """The replay CLI exits zero on a match and one on a mismatch.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Both statuses are correct.
        """
        with tempfile.TemporaryDirectory() as directory:
            target = _write_run(directory)
            status = _cli_status(target)
            mismatch = _mutated_status(target)
        self.assertEqual((status, mismatch), (0, 1))


def _cli_status(target: Path) -> int:
    """Run the replay CLI and return its status.

    Parameters
    ----------
    target : pathlib.Path
        Artifact directory.

    Returns
    -------
    int
        Exit status.
    """
    with redirect_stdout(io.StringIO()):
        return main([str(target)])


def _mutated_status(target: Path) -> int:
    """Corrupt the paired rate and replay again.

    Parameters
    ----------
    target : pathlib.Path
        Artifact directory.

    Returns
    -------
    int
        Exit status after the mutation.
    """
    path = target / "summary.json"
    summary = json.loads(path.read_text())
    summary["paired"]["mean"] = 1.0
    path.write_text(json.dumps(summary))
    return _cli_status(target)
