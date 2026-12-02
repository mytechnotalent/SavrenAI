"""Offline tests for candidate evidence-graph checks."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from meta_harness import evidence_graph
from meta_harness.models import Candidate
from meta_harness.models import SearchConfig
from meta_harness.pipeline import SearchPipeline

GATES = {
    "task_manifest": None,
    "final_task_manifest": None,
    "gate_command": "python check.py",
    "final_gate_command": "python validate.py",
}
_DEFAULTS = {
    "candidate_id": "c1",
    "source": "test",
    "proposal": "score 0.90",
    "score": 0.9,
    "gate1": {"score": 0.9, "passed": True},
    "gate2": {"score": 0.9, "final_passed": True, "independent": True},
    "dynamic_test": {
        "passed": True,
        "final_passed": True,
        "consistent": True,
        "disagreement": False,
        "review_tests_passed": True,
    },
    "review": {"passed": True, "tests": ["assert solve(1) == 2"]},
}


def _candidate(**overrides) -> Candidate:
    """Build a candidate with traceable default evidence.

    Parameters
    ----------
    **overrides : dict
        Candidate field overrides.

    Returns
    -------
    Candidate
        Candidate ready for evidence checks.
    """
    fields = dict(_DEFAULTS)
    fields.update(overrides)
    return Candidate(**fields)


def _config(**overrides) -> SearchConfig:
    """Build a search configuration with separate gates.

    Parameters
    ----------
    **overrides : dict
        Configuration field overrides.

    Returns
    -------
    SearchConfig
        Search configuration.
    """
    fields = dict(GATES)
    fields.update(overrides)
    return SearchConfig(**fields)


def _check(candidate, history=None, config=None) -> dict:
    """Run the evidence check with default history and config.

    Parameters
    ----------
    candidate : Candidate
        Candidate under check.
    history : list[Candidate] or None
        Earlier records.
    config : SearchConfig or None
        Search configuration.

    Returns
    -------
    dict
        Evidence record.
    """
    return evidence_graph.check_candidate(
        candidate, history or [], config or _config()
    )


def _rules(record) -> dict:
    """Map rule names to statuses.

    Parameters
    ----------
    record : dict
        Evidence record.

    Returns
    -------
    dict
        Rule name to status mapping.
    """
    return {item["rule"]: item["status"] for item in record["findings"]}


def _write_manifest(directory: Path) -> Path:
    """Write one small manifest file.

    Parameters
    ----------
    directory : pathlib.Path
        Parent directory.

    Returns
    -------
    pathlib.Path
        Manifest path.
    """
    path = directory / "manifest.json"
    path.write_text('[{"id": "one"}]', encoding="utf-8")
    return path


def _manifest_path() -> str:
    """Return the starter benchmark manifest path.

    Parameters
    ----------
    None

    Returns
    -------
    str
        Absolute manifest path.
    """
    here = Path(__file__).resolve().parent
    return str(here.parent / "benchmarks" / "starter" / "manifest.json")


def _proposer(seed, history):
    """Return the starter reference solution as one candidate.

    Parameters
    ----------
    seed : str
        Initial task description.
    history : list[Candidate]
        Prior records.

    Returns
    -------
    list[Candidate]
        One candidate.
    """
    root = Path(__file__).resolve().parent.parent
    path = root / "benchmarks" / "starter" / "reference_solution.py"
    return [Candidate("c1", "test", path.read_text(encoding="utf-8"))]


def _search_config() -> SearchConfig:
    """Build a one-iteration manifest search configuration.

    Parameters
    ----------
    None

    Returns
    -------
    SearchConfig
        Search configuration.
    """
    return SearchConfig(
        iterations=1,
        proposers_per_iteration=1,
        target_score=1.0,
        use_docker=False,
        use_web_search=False,
        task_manifest=_manifest_path(),
    )


def _run_search(value: str, workspace: Path):
    """Run one search with a fixed evidence mode.

    Parameters
    ----------
    value : str
        Evidence-graph mode.
    workspace : pathlib.Path
        Artifact directory.

    Returns
    -------
    SearchResult
        Completed search.
    """
    with patch.dict(os.environ, {"HARNESS_EVIDENCE_GRAPH": value}):
        pipeline = SearchPipeline(
            _search_config(), client=_Client(), workspace=workspace
        )
        return pipeline.run("seed", _proposer)


def _mode(value) -> str:
    """Read the mode under one environment value.

    Parameters
    ----------
    value : str or None
        Environment value, or ``None`` to clear it.

    Returns
    -------
    str
        Resolved mode.
    """
    environment = {} if value is None else {"HARNESS_EVIDENCE_GRAPH": value}
    with patch.dict(os.environ, environment):
        if value is None:
            os.environ.pop("HARNESS_EVIDENCE_GRAPH", None)
        return evidence_graph.mode()


def _ratchet(candidate, value: str) -> bool:
    """Ask the ratchet rule under one mode.

    Parameters
    ----------
    candidate : Candidate
        Candidate under check.
    value : str
        Evidence-graph mode.

    Returns
    -------
    bool
        Whether the candidate may ratchet.
    """
    with patch.dict(os.environ, {"HARNESS_EVIDENCE_GRAPH": value}):
        return evidence_graph.allows_ratchet(candidate)


class _Client:
    """Return a passing reviewer response."""

    def complete(self, system, user, temperature=0.2):
        """Return a passing review.

        Parameters
        ----------
        system : str
            Agent instruction.
        user : str
            Agent payload.
        temperature : float
            Unused sampling temperature.

        Returns
        -------
        str
            Passing review JSON.
        """
        return '{"passed": true, "blockers": [], "tests": []}'


class EvidenceGraphTests(unittest.TestCase):
    """Verify each evidence rule and the ratchet gate."""

    def test_traceable_candidate_is_verified(self) -> None:
        """Fully recorded evidence produces a verified verdict.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The verdict is verified and every rule passes.
        """
        record = _check(_candidate())
        statuses = _rules(record).values()
        self.assertEqual(record["verdict"], evidence_graph.VERIFIED)
        self.assertTrue(all(item == "pass" for item in statuses))

    def test_unresolved_claim_is_unverified(self) -> None:
        """A stated metric that is absent from artifacts is unverified.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The claims rule warns.
        """
        record = _check(_candidate(proposal="accuracy 0.77"))
        self.assertEqual(record["verdict"], evidence_graph.UNVERIFIED)
        self.assertEqual(_rules(record)["claims"], "warn")

    def test_score_without_gate_record_is_contradicted(self) -> None:
        """A score that no gate recorded is contradicted.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The provenance rule fails.
        """
        record = _check(_candidate(score=0.95))
        self.assertEqual(record["verdict"], evidence_graph.CONTRADICTED)
        self.assertEqual(_rules(record)["provenance"], "fail")

    def test_reused_manifest_is_contradicted(self) -> None:
        """Identical gate manifests are contradicted.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The provenance rule fails on equal hashes.
        """
        with tempfile.TemporaryDirectory() as directory:
            path = _write_manifest(Path(directory))
            config = _config(
                final_task_manifest=str(path), task_manifest=str(path)
            )
            record = _check(_candidate(), config=config)
        self.assertEqual(record["verdict"], evidence_graph.CONTRADICTED)

    def test_reused_command_is_contradicted(self) -> None:
        """Identical gate commands are contradicted.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The provenance rule fails.
        """
        config = _config(final_gate_command="python check.py")
        record = _check(_candidate(), config=config)
        self.assertEqual(record["verdict"], evidence_graph.CONTRADICTED)

    def test_missing_independent_gate_is_unverified(self) -> None:
        """A single gate leaves provenance unverified.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The provenance rule warns.
        """
        config = _config(final_gate_command=None)
        record = _check(_candidate(), config=config)
        self.assertEqual(_rules(record)["provenance"], "warn")

    def test_gate_disagreement_is_contradicted(self) -> None:
        """Disagreeing gates are contradicted.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The reruns rule fails.
        """
        test = dict(_DEFAULTS["dynamic_test"], disagreement=True)
        record = _check(_candidate(dynamic_test=test))
        self.assertEqual(record["verdict"], evidence_graph.CONTRADICTED)

    def test_flaky_reruns_are_contradicted(self) -> None:
        """Reruns with different scores are contradicted.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The reruns rule fails.
        """
        test = dict(_DEFAULTS["dynamic_test"], consistent=False)
        record = _check(_candidate(dynamic_test=test))
        self.assertEqual(_rules(record)["reruns"], "fail")

    def test_missing_reruns_are_unverified(self) -> None:
        """A winner without rerun evidence is unverified.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The reruns rule warns.
        """
        test = dict(_DEFAULTS["dynamic_test"], consistent=None)
        record = _check(_candidate(dynamic_test=test))
        self.assertEqual(_rules(record)["reruns"], "warn")

    def test_constant_tests_are_unverified(self) -> None:
        """Reviewer tests that assert constants are unverified.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The tests rule warns.
        """
        review = {"passed": True, "tests": ["assert True"]}
        record = _check(_candidate(review=review))
        self.assertEqual(_rules(record)["tests"], "warn")

    def test_failed_review_tests_are_contradicted(self) -> None:
        """Failing reviewer tests are contradicted.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The tests rule fails.
        """
        test = dict(_DEFAULTS["dynamic_test"], review_tests_passed=False)
        record = _check(_candidate(dynamic_test=test))
        self.assertEqual(_rules(record)["tests"], "fail")

    def test_reused_artifact_is_contradicted(self) -> None:
        """A relabelled earlier winner is contradicted.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The reuse rule fails.
        """
        prior = _candidate(candidate_id="c0")
        record = _check(_candidate(), history=[prior])
        self.assertEqual(_rules(record)["reuse"], "fail")

    def test_duplicate_proposal_is_unverified(self) -> None:
        """An identical proposal with new scores is unverified.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The reuse rule warns.
        """
        prior = _candidate(
            candidate_id="c0",
            score=0.5,
            gate1={"score": 0.5},
            gate2={"score": 0.5},
        )
        record = _check(_candidate(), history=[prior])
        self.assertEqual(_rules(record)["reuse"], "warn")

    def test_mode_defaults_and_validates(self) -> None:
        """The mode accepts known values and defaults to advisory.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Unknown values fall back to advisory.
        """
        values = [None, "bogus", "enforce", "OFF"]
        results = [_mode(value) for value in values]
        self.assertEqual(results, ["advisory", "advisory", "enforce", "off"])

    def test_enforce_requires_verified_evidence(self) -> None:
        """Only verified evidence may ratchet in enforce mode.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Advisory allows the ratchet; enforce blocks unverified evidence.
        """
        candidate = _candidate(evidence={"verdict": "unverified"})
        verified = _candidate(evidence={"verdict": "verified"})
        self.assertTrue(_ratchet(candidate, "advisory"))
        self.assertFalse(_ratchet(candidate, "enforce"))
        self.assertTrue(_ratchet(verified, "enforce"))

    def test_public_verdict_hides_findings(self) -> None:
        """The public summary omits detailed findings.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Only verdict and rule names are exposed.
        """
        candidate = _candidate(evidence=_check(_candidate()))
        summary = evidence_graph.public_verdict(candidate)
        self.assertNotIn("findings", summary)
        self.assertEqual(summary["verdict"], evidence_graph.VERIFIED)

    def test_public_verdict_is_empty_without_evidence(self) -> None:
        """A skipped check exposes no verdict to stage context.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The summary is an empty mapping.
        """
        self.assertEqual(evidence_graph.public_verdict(_candidate()), {})

    def test_off_mode_writes_no_evidence_artifact(self) -> None:
        """Off mode leaves the workspace untouched.

        Parameters
        ----------
        None

        Returns
        -------
        None
            No evidence file exists and history carries an empty summary.
        """
        with tempfile.TemporaryDirectory() as directory:
            result = _run_search("off", Path(directory))
            paths = list(Path(directory).glob("**/evidence.json"))
        self.assertIsNotNone(result.winner)
        self.assertEqual(paths, [])
        self.assertEqual(result.history[0].evidence, {})

    def test_pipeline_writes_evidence_artifact(self) -> None:
        """Advisory mode records evidence without blocking the winner.

        Parameters
        ----------
        None

        Returns
        -------
        None
            ``evidence.json`` exists with an unverified verdict.
        """
        with tempfile.TemporaryDirectory() as directory:
            result = _run_search("advisory", Path(directory))
            paths = list(Path(directory).glob("**/evidence.json"))
            payload = json.loads(paths[0].read_text())
        self.assertIsNotNone(result.winner)
        self.assertEqual(payload["verdict"], evidence_graph.UNVERIFIED)

    def test_candidate_artifact_includes_evidence(self) -> None:
        """The candidate artifact carries the evidence record.

        Parameters
        ----------
        None

        Returns
        -------
        None
            ``candidate.json`` includes a verdict.
        """
        with tempfile.TemporaryDirectory() as directory:
            _run_search("advisory", Path(directory))
            paths = list(Path(directory).glob("**/candidate.json"))
            payload = json.loads(paths[0].read_text())
        self.assertIn("verdict", payload["evidence"])

    def test_enforce_blocks_unverified_winner(self) -> None:
        """Enforce mode refuses a winner with unverified evidence.

        Parameters
        ----------
        None

        Returns
        -------
        None
            No winner is selected.
        """
        with tempfile.TemporaryDirectory() as directory:
            result = _run_search("enforce", Path(directory))
        self.assertIsNone(result.winner)


if __name__ == "__main__":
    unittest.main()
