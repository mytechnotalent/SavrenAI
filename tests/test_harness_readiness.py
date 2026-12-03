"""Offline tests for the harness readiness report."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import ExitStack
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts.harness_readiness import bfcl_status
from scripts.harness_readiness import build_report
from scripts.harness_readiness import latest_run
from scripts.harness_readiness import main


def _summary() -> dict:
    """Return a minimal campaign summary payload.

    Parameters
    ----------
    None

    Returns
    -------
    dict
        Summary with rates and cost.
    """
    payload = {"benchmark": "bfcl", "model": "test-model"}
    payload["repeats"] = 5
    payload["citable"] = True
    payload["baseline"] = {"mean": 0.8}
    payload["harness"] = {"mean": 0.9}
    payload["paired"] = {"mean": 0.1}
    payload["cost"] = {"harness": {"prompt_tokens": 1200.0, "elapsed": 4.0}}
    return payload


def _write_summary(directory: str) -> Path:
    """Write one summary under a run directory.

    Parameters
    ----------
    directory : str
        Temporary directory.

    Returns
    -------
    pathlib.Path
        Summary path.
    """
    path = Path(directory) / "run-a" / "summary.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(_summary()), encoding="utf-8")
    return path


class LatestRunTests(unittest.TestCase):
    """Verify recent-artifact discovery."""

    def test_missing_directory_returns_none(self) -> None:
        """An empty runs directory has no latest run.

        Parameters
        ----------
        None

        Returns
        -------
        None
            ``None`` is returned.
        """
        with tempfile.TemporaryDirectory() as directory:
            self.assertIsNone(latest_run(Path(directory)))

    def test_reads_summary_fields(self) -> None:
        """A summary is flattened into the fields the report prints.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Rates and token count match the summary.
        """
        with tempfile.TemporaryDirectory() as directory:
            _write_summary(directory)
            run = latest_run(Path(directory))
        self.assertEqual(run["benchmark"], "bfcl")
        self.assertEqual(run["delta"], 0.1)
        self.assertEqual(run["prompt_tokens"], 1200.0)


class ReportTests(unittest.TestCase):
    """Verify report assembly without network or model access."""

    def test_build_report_shape(self) -> None:
        """The report joins commit, provider, suite, and run state.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Every expected key is present.
        """
        with tempfile.TemporaryDirectory() as directory:
            with _report_patches():
                report = build_report(directory)
        self.assertEqual(report["commit"], "abc1234")
        self.assertEqual(report["provider"]["name"], "opencode")
        self.assertTrue(report["bfcl"]["installed"])
        self.assertFalse(report["docker"])

    def test_missing_checker_is_reported(self) -> None:
        """A missing official checker is reported as not installed.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The status is a clean false value.
        """
        with patch(
            "scripts.harness_readiness.bfcl.data_root",
            side_effect=RuntimeError("missing"),
        ):
            status = bfcl_status()
        self.assertFalse(status["installed"])


class CliTests(unittest.TestCase):
    """Verify the command line output contract."""

    def test_json_output(self) -> None:
        """The JSON flag prints the assembled report.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The output parses as the report payload.
        """
        payload = {"commit": "abc1234", "provider": {"name": "opencode"}}
        output = io.StringIO()
        with _patches({"build_report": payload}):
            with redirect_stdout(output):
                status = main(["--json"])
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(output.getvalue()), payload)


_REPORT_VALUES = {
    "commit_hash": "abc1234",
    "provider_status": {"name": "opencode", "model": "m", "key": True},
    "bfcl_status": {"installed": True, "data_root": "/d", "categories": 13},
    "latest_run": None,
}


def _report_patches():
    """Patch the report's external probes.

    Parameters
    ----------
    None

    Returns
    -------
    object
        Context manager applying every patch.
    """
    return _patches(_REPORT_VALUES)


def _patches(mapping: dict):
    """Patch named readiness probes with fixed return values.

    Parameters
    ----------
    mapping : dict
        Probe name to return value.

    Returns
    -------
    object
        Context manager applying every patch.
    """
    stack = ExitStack()
    for name, value in mapping.items():
        target = f"scripts.harness_readiness.{name}"
        stack.enter_context(patch(target, return_value=value))
    stack.enter_context(
        patch("scripts.harness_readiness.shutil.which", return_value=None)
    )
    return stack
