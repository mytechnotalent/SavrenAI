"""Offline tests for the OpenBench candidate manifest."""

from __future__ import annotations

import tomllib
import unittest
from pathlib import Path

MANIFEST = Path("benchmarks/openbench/savrenai.toml")


def _load() -> dict:
    """Load the candidate manifest.

    Parameters
    ----------
    None

    Returns
    -------
    dict
        Parsed manifest.
    """
    return tomllib.loads(MANIFEST.read_text(encoding="utf-8"))


class ManifestTests(unittest.TestCase):
    """Verify the candidate contract without running OpenBench."""

    def test_identity(self) -> None:
        """The manifest is a named OpenBench candidate.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The kind and name are correct.
        """
        data = _load()
        self.assertEqual(data["kind"], "manifest")
        self.assertEqual(data["name"], "savrenai")

    def test_command_has_model_and_workspace(self) -> None:
        """The command pins the model and disposable workspace.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The required placeholders are present.
        """
        command = _load()["command"]
        self.assertIn("--model", command)
        self.assertIn("{model}", command)
        self.assertIn("--workspace", command)
        self.assertIn("{workspace}", command)
        self.assertIn("{prompt}", command)

    def test_provider_key_is_forwarded(self) -> None:
        """The adapter forwards only the provider settings it needs.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The OpenCode key name is declared.
        """
        data = _load()
        self.assertIn("OPENCODE_API_KEY", data["pass_env"])
        self.assertIn("HARNESS_PROVIDER", data["pass_env"])

    def test_model_mapping_and_unmetered_flag(self) -> None:
        """The canonical model maps and the token basis is honest.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The mapping and unmetered flag are set.
        """
        data = _load()
        self.assertEqual(
            data["models"]["deepseek-v4-flash"], "deepseek-v4.1-flash"
        )
        self.assertTrue(data["unmetered"])
