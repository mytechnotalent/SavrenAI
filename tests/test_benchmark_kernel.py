"""Offline tests for the benchmark kernel and campaign CLI."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from meta_harness.evalbench.baseline import BaselineRunner
from meta_harness.evalbench.cases import Case
from meta_harness.evalbench.harness_run import HarnessRunner
from meta_harness.evalbench.harness_run import _case_system
from meta_harness.evalbench.harness_run import _tool_validation
from meta_harness.evalbench.kernel import ARTIFACTS
from meta_harness.evalbench.kernel import CITABLE_REPEATS
from meta_harness.evalbench.kernel import CaseAdapter
from meta_harness.evalbench.kernel import CaseRunner
from meta_harness.evalbench.kernel import GradeResult
from meta_harness.evalbench.kernel import ManifestAdapter
from meta_harness.evalbench.kernel import RunSpec
from meta_harness.evalbench.kernel import TaskOutcome
from meta_harness.evalbench.kernel import WorkspaceRunner
from meta_harness.evalbench.kernel import _flag_scope
from meta_harness.evalbench.kernel import config_payload
from meta_harness.evalbench.kernel import exit_gate
from meta_harness.evalbench.kernel import load_manifest_tasks
from meta_harness.evalbench.kernel import paired_delta
from meta_harness.evalbench.kernel import rate_stats
from meta_harness.evalbench.kernel import run_campaign
from meta_harness.evalbench.kernel import wilson_interval
from scripts.benchmark_campaign import main

REVIEW_OFF = {
    "HARNESS_ANSWER_REVIEW": "0",
    "HARNESS_ANSWER_LEDGER": "off",
    "HARNESS_ANSWER_INVARIANTS": "off",
    "HARNESS_REQUIREMENT_CHECK": "off",
    "HARNESS_ANSWER_TESTS": "0",
    "HARNESS_AUTO_VERIFY": "0",
}

_PACKAGE = "def value():\n    return 1\n"

_TEST = (
    "import unittest\n"
    "from pkg import value\n"
    "\n"
    "class T(unittest.TestCase):\n"
    "    def test_value(self):\n"
    "        self.assertEqual(value(), 1)\n"
)

_ENTRY = {
    "id": "t1",
    "workspace": "workspace",
    "test": "test_pkg.py",
    "prompt": "implement value",
}


class _Configured:
    """Adapter double that declares a pinned suite configuration."""

    name = "suite"
    version = "1"
    config = {"categories": ["a"]}


class _Task:
    """Minimal task record for kernel tests."""

    def __init__(self, task_id: str, prompt: str = "do it") -> None:
        """Store the task id and prompt.

        Parameters
        ----------
        task_id : str
            Task identifier.
        prompt : str
            Visible instruction text.

        Returns
        -------
        None
            The task is ready.
        """
        self.id = task_id
        self.prompt = prompt


class _Rooted:
    """Case runner that reports the workspace it was rooted at."""

    def __init__(self, root: Path) -> None:
        """Store the workspace root.

        Parameters
        ----------
        root : pathlib.Path
            Scratch workspace.

        Returns
        -------
        None
            The runner is ready.
        """
        self.root = root

    def run_case(self, task: _Task) -> dict:
        """Return the root text as the answer.

        Parameters
        ----------
        task : _Task
            Task being run.

        Returns
        -------
        dict
            Scored record with the root text.
        """
        return {"answer": str(self.root)}


class _WrappedTask:
    """Suite task that carries an evalbench case."""

    def __init__(self, task_id: str, case: Case) -> None:
        """Store the task id and case.

        Parameters
        ----------
        task_id : str
            Task identifier.
        case : Case
            Underlying benchmark case.

        Returns
        -------
        None
            The wrapper is ready.
        """
        self.id = task_id
        self.case = case


class _EchoCase:
    """Case runner that echoes the case prompt."""

    def run_case(self, case: Case) -> dict:
        """Return the case prompt as the answer.

        Parameters
        ----------
        case : Case
            Benchmark case.

        Returns
        -------
        dict
            Scored record with the prompt text.
        """
        return {"answer": case.prompt}


class _Run:
    """Deterministic runner that answers from a pass table."""

    def __init__(
        self, table: dict[str, bool] | None = None, error: str = ""
    ) -> None:
        """Store the answer table and failure target.

        Parameters
        ----------
        table : dict[str, bool] or None
            Task id to passing answer.
        error : str
            Task id that raises, empty for none.

        Returns
        -------
        None
            The runner is ready.
        """
        self.table = table or {}
        self.error = error
        self.seen: list[str] = []

    def run(self, task: _Task, workspace: Path, prompt: str) -> TaskOutcome:
        """Record the call and return a passing or failing answer.

        Parameters
        ----------
        task : _Task
            Task being run.
        workspace : pathlib.Path
            Workspace root.
        prompt : str
            Visible instruction text.

        Returns
        -------
        TaskOutcome
            Outcome, or an exception for the failure target.
        """
        self.seen.append(task.id)
        if task.id == self.error:
            raise RuntimeError("boom")
        answer = "pass" if self.table.get(task.id) else "fail"
        return TaskOutcome(answer=answer)


class _Grade(CaseAdapter):
    """Case adapter with a fixed per-task grade table."""

    def __init__(self, cases: list[Case], table: dict[str, bool]) -> None:
        """Store the cases, grade table, and cleanup log.

        Parameters
        ----------
        cases : list[Case]
            Benchmark cases.
        table : dict[str, bool]
            Task id to grade.

        Returns
        -------
        None
            The adapter is ready.
        """
        super().__init__(cases)
        self.table = table
        self.cleaned: list[Path] = []

    def grade(
        self, workspace: Path, task: _Task, outcome: TaskOutcome
    ) -> GradeResult:
        """Pass a task only when it answered without an error.

        Parameters
        ----------
        workspace : pathlib.Path
            Workspace root.
        task : _Task
            Task being graded.
        outcome : TaskOutcome
            Runner outcome.

        Returns
        -------
        GradeResult
            Whether the answer passed.
        """
        return GradeResult(
            not outcome.error and outcome.answer == "pass",
            f"{task.id} checked",
        )

    def cleanup(self, workspace: Path) -> None:
        """Record the released workspace.

        Parameters
        ----------
        workspace : pathlib.Path
            Workspace root.

        Returns
        -------
        None
            The path is logged.
        """
        self.cleaned.append(Path(workspace))


class _Client:
    """Deterministic offline client with usage counters."""

    def __init__(self, answer: str = "final answer") -> None:
        """Store the fixed answer and zeroed usage.

        Parameters
        ----------
        answer : str
            Fixed answer text.

        Returns
        -------
        None
            The client is ready.
        """
        self.answer = answer
        self.model = "fake-model"
        self.provider = "fake"
        self.call_count = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.cost = 0.0
        self.model_seconds = 0.0

    def chat(self, messages, tools):
        """Return the fixed answer as a chat response.

        Parameters
        ----------
        messages : list[dict]
            Conversation messages.
        tools : list[dict]
            Tool schemas.

        Returns
        -------
        dict
            Chat response body.
        """
        self.call_count += 1
        message = {"role": "assistant", "content": self.answer}
        return {"choices": [{"message": message}]}

    def complete(self, system, user, temperature=0.2):
        """Return the fixed answer as plain text.

        Parameters
        ----------
        system : str
            System instruction.
        user : str
            User payload.
        temperature : float
            Sampling temperature.

        Returns
        -------
        str
            Fixed answer.
        """
        self.call_count += 1
        return self.answer


class _BoomClient:
    """Offline client that always raises."""

    def chat(self, messages, tools):
        """Raise a fixed failure.

        Parameters
        ----------
        messages : list[dict]
            Conversation messages.
        tools : list[dict]
            Tool schemas.

        Returns
        -------
        dict
            Never returns.
        """
        raise RuntimeError("client failed")

    def complete(self, system, user, temperature=0.2):
        """Raise a fixed failure.

        Parameters
        ----------
        system : str
            System instruction.
        user : str
            User payload.
        temperature : float
            Sampling temperature.

        Returns
        -------
        str
            Never returns.
        """
        raise RuntimeError("client failed")


def _rows() -> list[dict]:
    """Build two-task records with one partial pass.

    Parameters
    ----------
    None

    Returns
    -------
    list[dict]
        Run records for two repeats.
    """
    return [
        {"task_id": "a", "repeat": 1, "passed": True},
        {"task_id": "a", "repeat": 2, "passed": True},
        {"task_id": "b", "repeat": 1, "passed": True},
        {"task_id": "b", "repeat": 2, "passed": False},
    ]


def _better_rows() -> list[dict]:
    """Build a harness record set that passes both tasks.

    Parameters
    ----------
    None

    Returns
    -------
    list[dict]
        Run records for two repeats.
    """
    return [dict(row, passed=True) for row in _rows()]


def _spec(repeats: int = CITABLE_REPEATS, hypothesis: str = "h") -> RunSpec:
    """Build a protocol specification for tests.

    Parameters
    ----------
    repeats : int
        Repeat count.
    hypothesis : str
        Registered claim.

    Returns
    -------
    RunSpec
        Specification with a fake model.
    """
    return RunSpec(
        "demo",
        "1",
        "fake",
        repeats=repeats,
        commit="abc",
        hypothesis=hypothesis,
    )


def _manifest(directory: str) -> Path:
    """Create a minimal workspace manifest inside a directory.

    Parameters
    ----------
    directory : str
        Temporary directory.

    Returns
    -------
    pathlib.Path
        Manifest path.
    """
    base = Path(directory)
    workspace = base / "workspace"
    workspace.mkdir()
    (workspace / "pkg.py").write_text(_PACKAGE, encoding="utf-8")
    (base / "test_pkg.py").write_text(_TEST, encoding="utf-8")
    manifest = base / "manifest.json"
    manifest.write_text(json.dumps([_ENTRY]), encoding="utf-8")
    return manifest


class WilsonTests(unittest.TestCase):
    """Verify the two-sided interval."""

    def test_empty_sample_is_zero(self) -> None:
        """An empty sample returns a zero interval.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Both bounds are zero.
        """
        self.assertEqual(wilson_interval(0, 0), (0.0, 0.0))

    def test_half_sample_brackets_rate(self) -> None:
        """A half sample brackets one half.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The bounds sit below and above the rate.
        """
        low, high = wilson_interval(5, 10)
        self.assertLess(low, 0.5)
        self.assertGreater(high, 0.5)

    def test_perfect_sample_has_high_floor(self) -> None:
        """A perfect sample keeps a high lower bound.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The lower bound stays above zero.
        """
        low, high = wilson_interval(10, 10)
        self.assertGreater(low, 0.7)
        self.assertLessEqual(high, 1.0)


class StatisticsTests(unittest.TestCase):
    """Verify rate, paired, and gate statistics."""

    def test_rate_stats_fractions(self) -> None:
        """Rate statistics average per-task fractions.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Mean, spread, task count, and pass count match.
        """
        stats = rate_stats(_rows())
        self.assertEqual(stats["mean"], 0.75)
        self.assertEqual(stats["min"], 0.5)
        self.assertEqual(stats["max"], 1.0)
        self.assertEqual(stats["tasks"], 2)

    def test_paired_delta_outcomes(self) -> None:
        """Paired deltas count wins, losses, and ties.

        Parameters
        ----------
        None

        Returns
        -------
        None
            One win and one tie are reported.
        """
        delta = paired_delta(_rows(), _better_rows())
        self.assertEqual(delta["mean"], 0.25)
        self.assertEqual(delta["wins"], 1)
        self.assertEqual(delta["ties"], 1)

    def test_exit_gate_checks(self) -> None:
        """The exit gate combines citation, delta, and cost.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Each failing condition blocks the gate.
        """
        summary = _summary(cost=2.0)
        self.assertFalse(exit_gate(summary, 0.5, 1.0)["passed"])
        self.assertFalse(exit_gate(_summary(delta=0.1), 0.5, None)["passed"])
        self.assertFalse(exit_gate(_summary(cost=2.0), 0.0, 1.0)["cost"])
        self.assertTrue(exit_gate(_summary(), 0.0, None)["passed"])


def _summary(cost: float = 0.0, delta: float = 0.5) -> dict:
    """Build a summary payload for gate tests.

    Parameters
    ----------
    cost : float
        Harness cost.
    delta : float
        Paired mean delta.

    Returns
    -------
    dict
        Minimal summary.
    """
    return {
        "citable": True,
        "paired": {"mean": delta},
        "cost": {"harness": {"cost": cost}},
    }


class CampaignTests(unittest.TestCase):
    """Verify the paired campaign loop and artifacts."""

    def test_config_payload_includes_adapter_config(self) -> None:
        """A declared adapter configuration is pinned in the artifact.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The split configuration is recorded beside the adapter identity.
        """
        spec = RunSpec("b", "1", "m")
        payload = config_payload(_Configured(), spec)
        self.assertEqual(payload["adapter_config"], {"categories": ["a"]})
        self.assertEqual(payload["adapter_version"], "1")

    def test_campaign_writes_artifacts(self) -> None:
        """A full campaign writes every protocol artifact.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Files exist and the summary carries the delta.
        """
        with tempfile.TemporaryDirectory() as directory:
            summary, names, config, checker = _artifact_campaign(directory)
        self.assertEqual(names, set(ARTIFACTS))
        observed = (summary["paired"]["mean"], config["commit"])
        self.assertEqual(observed, (0.5, "abc"))
        self.assertIn("a checked", checker)

    def test_campaign_marks_short_runs_uncitable(self) -> None:
        """Fewer than the citable floor blocks citation.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The summary and gate both report uncitable.
        """
        tasks = [_Task("a")]
        adapter = _Grade([], {"a": True})
        with tempfile.TemporaryDirectory() as directory:
            summary = _campaign_run(adapter, tasks, directory, repeats=2)
        self.assertFalse(summary["citable"])
        self.assertFalse(exit_gate(summary)["citable"])

    def test_runner_error_is_failed_task(self) -> None:
        """A runner exception becomes a failed record.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The record carries the error and no pass.
        """
        tasks = [_Task("a")]
        adapter = _Grade([], {"a": True})
        with tempfile.TemporaryDirectory() as directory:
            summary = _campaign_run(adapter, tasks, directory, error="a")
        self.assertEqual(summary["baseline"]["mean"], 0.0)

    def test_cleanup_runs_per_task(self) -> None:
        """Cleanup is called once per task and repeat.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Four workspaces are released.
        """
        tasks = [_Task("a"), _Task("b")]
        adapter = _Grade([], {"a": True, "b": True})
        with tempfile.TemporaryDirectory() as directory:
            _campaign_run(adapter, tasks, directory, repeats=2)
        self.assertEqual(len(adapter.cleaned), 8)

    def test_campaign_requires_hypothesis_for_citation(self) -> None:
        """An empty hypothesis blocks citation even at five repeats.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The summary reports an uncitable run.
        """
        tasks = [_Task("a")]
        adapter = _Grade([], {"a": True})
        with tempfile.TemporaryDirectory() as directory:
            summary = _campaign_run(adapter, tasks, directory, hypothesis="")
        self.assertFalse(summary["citable"])

    def test_campaign_rejects_zero_repeats(self) -> None:
        """A zero-repeat campaign is rejected before it runs.

        Parameters
        ----------
        None

        Returns
        -------
        None
            A ValueError names the repeat floor.
        """
        adapter = _Grade([], {"a": True})
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                _campaign_run(adapter, [_Task("a")], directory, repeats=0)


def _campaign_run(
    adapter,
    tasks,
    directory: str,
    repeats: int = CITABLE_REPEATS,
    error: str = "",
    hypothesis: str = "h",
) -> dict:
    """Run a campaign with cheap fixed runners.

    Parameters
    ----------
    adapter : _Grade
        Grade adapter.
    tasks : list
        Tasks to run.
    directory : str
        Artifact directory.
    repeats : int
        Repeat count.
    error : str
        Task that raises in the baseline runner.
    hypothesis : str
        Registered claim.

    Returns
    -------
    dict
        Campaign summary.
    """
    baseline = _Run(error=error)
    harness = _Run(adapter.table)
    spec = _spec(repeats, hypothesis)
    return run_campaign(adapter, tasks, baseline, harness, spec, directory)


def _read_json(path: Path) -> dict:
    """Read one JSON artifact.

    Parameters
    ----------
    path : pathlib.Path
        Artifact path.

    Returns
    -------
    dict
        Parsed payload.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def _artifact_state(directory: str) -> tuple[set[str], dict, str]:
    """Read the artifact names, configuration, and checker output.

    Parameters
    ----------
    directory : str
        Artifact directory.

    Returns
    -------
    tuple[set[str], dict, str]
        File names, parsed configuration, and checker text.
    """
    names = {path.name for path in Path(directory).iterdir()}
    config = _read_json(Path(directory) / "config.json")
    checker = (Path(directory) / "checker-output.txt").read_text()
    return names, config, checker


def _artifact_campaign(directory: str) -> tuple[dict, set, dict, str]:
    """Run a two-task campaign and read its artifacts.

    Parameters
    ----------
    directory : str
        Artifact directory.

    Returns
    -------
    tuple[dict, set, dict, str]
        Summary, file names, configuration, and checker text.
    """
    tasks = [_Task("a"), _Task("b")]
    adapter = _Grade([], {"a": True, "b": False})
    summary = _campaign_run(adapter, tasks, directory)
    names, config, checker = _artifact_state(directory)
    return summary, names, config, checker


class HarnessPromptTests(unittest.TestCase):
    """Verify task-kind system-prompt selection."""

    def test_tool_case_uses_tool_prompt(self) -> None:
        """A tool case selects the lean function-calling prompt.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The prompt names function calling.
        """
        prompt = _case_system(Case("c1", "tool", "call it"))
        self.assertIn("function-calling", prompt)

    def test_qa_case_uses_default_prompt(self) -> None:
        """A question-answering case keeps the product prompt.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The override is absent.
        """
        self.assertIsNone(_case_system(Case("c1", "qa", "answer")))

    def test_runner_wires_tool_prompt(self) -> None:
        """The runner passes the tool prompt into the agent.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The first message carries the tool prompt.
        """
        runner = HarnessRunner(_Client(), root=Path("."))
        agent = runner._agent(Case("c1", "tool", "call it"))
        self.assertIn("function-calling", agent.messages[0]["content"])

    def test_tool_validation_auto_for_tool_case(self) -> None:
        """Auto mode validates tool-kind cases.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Validation is enabled.
        """
        with patch.dict(os.environ, {"HARNESS_TOOL_VALIDATE": "auto"}):
            self.assertTrue(_tool_validation(Case("c1", "tool", "x")))

    def test_tool_validation_off_overrides_tool_case(self) -> None:
        """An explicit off value disables validation.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Validation is disabled.
        """
        with patch.dict(os.environ, {"HARNESS_TOOL_VALIDATE": "0"}):
            self.assertFalse(_tool_validation(Case("c1", "tool", "x")))

    def test_tool_validation_on_overrides_qa_case(self) -> None:
        """An explicit on value validates every case.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Validation is enabled for a non-tool case.
        """
        with patch.dict(os.environ, {"HARNESS_TOOL_VALIDATE": "1"}):
            self.assertTrue(_tool_validation(Case("c1", "qa", "x")))


class ResumeTests(unittest.TestCase):
    """Verify completed records are reused across campaigns."""

    def test_completed_records_are_not_rerun(self) -> None:
        """A second campaign skips every completed task repeat.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The runner sees each task once.
        """
        with tempfile.TemporaryDirectory() as directory:
            first, second = _resume_probe(directory, _spec(1))
        self.assertEqual(first, ["a"])
        self.assertEqual(second, ["a"])

    def test_mismatched_config_is_rejected(self) -> None:
        """Reusing an artifact directory with a new repeat count fails.

        Parameters
        ----------
        None

        Returns
        -------
        None
            A ValueError is raised.
        """
        with tempfile.TemporaryDirectory() as directory:
            _resume_probe(directory, _spec(1))
            with self.assertRaises(ValueError):
                _resume_probe(directory, _spec(2))


def _resume_probe(directory: str, spec: RunSpec) -> tuple[list, list]:
    """Run the same campaign twice and return the baseline call log.

    Parameters
    ----------
    directory : str
        Artifact directory.
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    tuple[list, list]
        Baseline task ids seen after each campaign.
    """
    task = _Task("a")
    adapter = _Grade([], {"a": True})
    baseline = _Run({"a": True})
    harness = _Run({"a": True})
    run_campaign(adapter, [task], baseline, harness, spec, directory)
    first = list(baseline.seen)
    run_campaign(adapter, [task], baseline, harness, spec, directory)
    return first, list(baseline.seen)


class ManifestTests(unittest.TestCase):
    """Verify the workspace adapter against a synthetic manifest."""

    def test_manifest_tasks_resolve_paths(self) -> None:
        """Manifest entries resolve beside the manifest file.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Workspace, test, and prompt are loaded.
        """
        with tempfile.TemporaryDirectory() as directory:
            tasks = load_manifest_tasks(_manifest(directory))
        self.assertEqual(tasks[0].id, "t1")
        self.assertEqual(tasks[0].prompt, "implement value")
        self.assertTrue(tasks[0].workspace.name == "workspace")

    def test_manifest_rejects_incomplete_entry(self) -> None:
        """An incomplete entry raises with its position.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The error names the entry.
        """
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps([{"id": "x"}]), encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                load_manifest_tasks(path)
        self.assertIn("entry 1", str(caught.exception))

    def test_manifest_adapter_grades_reference(self) -> None:
        """The adapter copies a workspace and passes its hidden test.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The reference package passes.
        """
        with tempfile.TemporaryDirectory() as directory:
            task = load_manifest_tasks(_manifest(directory))[0]
            result = _manifest_grade(task, directory)
        self.assertTrue(result.passed)

    def test_manifest_adapter_fails_wrong_code(self) -> None:
        """A wrong package fails the hidden test.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The broken package is rejected and its output is kept.
        """
        with tempfile.TemporaryDirectory() as directory:
            task = load_manifest_tasks(_manifest(directory))[0]
            task.workspace.joinpath("pkg.py").write_text(
                "def value():\n    return 2\n", encoding="utf-8"
            )
            result = _manifest_grade(task, directory)
        self.assertFalse(result.passed)
        self.assertTrue(result.output)

    def test_manifest_cleanup_removes_scratch(self) -> None:
        """Cleanup removes the prepared scratch directory.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The scratch path no longer exists.
        """
        with tempfile.TemporaryDirectory() as directory:
            task = load_manifest_tasks(_manifest(directory))[0]
            scratch = Path(directory) / "scratch"
            scratch.mkdir()
            adapter = ManifestAdapter()
            adapter.prepare(task, scratch)
            adapter.cleanup(scratch)
            self.assertFalse(scratch.exists())


def _manifest_grade(task, directory: str) -> GradeResult:
    """Prepare and grade one manifest task.

    Parameters
    ----------
    task : ManifestTask
        Task to grade.
    directory : str
        Temporary directory.

    Returns
    -------
    GradeResult
        Whether the hidden test passed and its output.
    """
    scratch = Path(directory) / "scratch"
    scratch.mkdir()
    adapter = ManifestAdapter()
    root = adapter.prepare(task, scratch)
    return adapter.grade(root, task, TaskOutcome())


class CaseBridgeTests(unittest.TestCase):
    """Verify the case adapter and runner bridge."""

    def test_case_bridge_scores_answer(self) -> None:
        """A case campaign passes with a fixed matching answer.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Both configurations score one.
        """
        case = Case("c1", "reasoning", "hello", expected=["final answer"])
        adapter = CaseAdapter([case])
        with tempfile.TemporaryDirectory() as directory:
            summary = _case_campaign(adapter, [case], directory)
        self.assertEqual(summary["harness"]["mean"], 1.0)

    def test_case_bridge_roots_runner(self) -> None:
        """A runner factory is called with each scratch workspace.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The factory saw the workspace root.
        """
        task = _Task("a")
        with tempfile.TemporaryDirectory() as directory:
            outcome = CaseRunner(_Rooted).run(task, Path(directory), "do it")
        self.assertEqual(outcome.answer, directory)

    def test_case_bridge_unwraps_task_case(self) -> None:
        """A suite wrapper is unwrapped before the case runner sees it.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The runner reads the wrapped case prompt.
        """
        case = Case("c1", "reasoning", "hello")
        task = _WrappedTask("c1", case)
        with tempfile.TemporaryDirectory() as directory:
            outcome = CaseRunner(_EchoCase()).run(task, Path(directory), "")
        self.assertEqual(outcome.answer, "hello")


class WorkspaceRunnerTests(unittest.TestCase):
    """Verify the workspace agent runner."""

    def test_flag_scope_restores_environment(self) -> None:
        """Flag scopes restore previous values and remove new ones.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The environment matches its starting state.
        """
        with patch.dict(os.environ, {"KEEP_FLAG": "1"}, clear=False):
            os.environ.pop("NEW_FLAG", None)
            with _flag_scope({"KEEP_FLAG": "0", "NEW_FLAG": "2"}):
                self.assertEqual(os.environ["KEEP_FLAG"], "0")
            self.assertEqual(os.environ["KEEP_FLAG"], "1")
            self.assertNotIn("NEW_FLAG", os.environ)

    def test_workspace_runner_returns_answer(self) -> None:
        """The workspace runner answers with the agent output.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The answer matches the fixed client text.
        """
        runner = WorkspaceRunner(_Client("workspace answer"), flags=REVIEW_OFF)
        with tempfile.TemporaryDirectory() as directory:
            outcome = runner.run(_Task("a"), Path(directory), "do it")
        self.assertEqual(outcome.answer, "workspace answer")
        self.assertEqual(outcome.error, "")

    def test_workspace_runner_captures_error(self) -> None:
        """A client failure becomes an error outcome.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The outcome carries the failure text.
        """
        runner = WorkspaceRunner(_BoomClient(), flags=REVIEW_OFF)
        with tempfile.TemporaryDirectory() as directory:
            outcome = runner.run(_Task("a"), Path(directory), "do it")
        self.assertIn("client failed", outcome.error)

    def test_workspace_runner_scopes_flags(self) -> None:
        """Environment overrides do not leak past a run.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The review flag keeps its outer value.
        """
        flags = dict(REVIEW_OFF, HARNESS_ANSWER_REVIEW="0")
        runner = WorkspaceRunner(_Client(), flags=flags)
        with patch.dict(os.environ, {"HARNESS_ANSWER_REVIEW": "1"}):
            with tempfile.TemporaryDirectory() as directory:
                runner.run(_Task("a"), Path(directory), "do it")
            self.assertEqual(os.environ["HARNESS_ANSWER_REVIEW"], "1")


def _case_campaign(adapter, cases, directory: str) -> dict:
    """Run a one-repeat case campaign with fixed clients.

    Parameters
    ----------
    adapter : CaseAdapter
        Case adapter.
    cases : list[Case]
        Cases to run.
    directory : str
        Artifact directory.

    Returns
    -------
    dict
        Campaign summary.
    """
    baseline = CaseRunner(BaselineRunner(_Client()))
    harness = CaseRunner(BaselineRunner(_Client()))
    return run_campaign(adapter, cases, baseline, harness, _spec(1), directory)


class CliTests(unittest.TestCase):
    """Verify the campaign CLI end to end."""

    def test_cli_writes_protocol_artifacts(self) -> None:
        """The CLI writes artifacts for an injected client.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The summary reports a perfect harness.
        """
        with tempfile.TemporaryDirectory() as directory:
            code = _run_cli(directory)
            summary = _read_json(Path(directory) / "summary.json")
        self.assertEqual(code, 0)
        self.assertEqual(summary["harness"]["mean"], 1.0)

    def test_cli_manifest_campaign(self) -> None:
        """The CLI runs a workspace manifest through the kernel.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Artifacts exist and the reference workspace passes.
        """
        with tempfile.TemporaryDirectory() as directory:
            code, summary = _run_manifest_cli(directory)
        self.assertEqual(code, 0)
        self.assertEqual(summary["harness"]["mean"], 1.0)


def _run_manifest_cli(directory: str) -> tuple[int, dict]:
    """Run the manifest campaign CLI and return its status and summary.

    Parameters
    ----------
    directory : str
        Temporary directory.

    Returns
    -------
    tuple[int, dict]
        Exit status and parsed summary.
    """
    manifest = _manifest(directory)
    out = Path(directory) / "out"
    argv = _manifest_argv(manifest, out)
    with patch.dict(os.environ, REVIEW_OFF):
        code = main(argv, client=_Client())
    return code, _read_json(out / "summary.json")


def _manifest_argv(manifest: Path, out: Path) -> list[str]:
    """Build the CLI arguments for a one-repeat manifest campaign.

    Parameters
    ----------
    manifest : pathlib.Path
        Workspace manifest.
    out : pathlib.Path
        Artifact directory.

    Returns
    -------
    list[str]
        Command line arguments.
    """
    argv = ["--manifest", str(manifest), "--out", str(out)]
    argv.extend(["--repeats", "1", "--commit", "abc"])
    return argv


def _run_cli(directory: str) -> int:
    """Drive one campaign CLI run in a temporary directory.

    Parameters
    ----------
    directory : str
        Temporary directory.

    Returns
    -------
    int
        Exit status.
    """
    cases = Path(directory) / "cases.jsonl"
    _write_case(cases)
    argv = ["--cases", str(cases), "--out", directory, "--repeats", "1"]
    argv.extend(["--commit", "abc"])
    with patch.dict(os.environ, REVIEW_OFF):
        return main(argv, client=_Client())


def _write_case(path: Path) -> None:
    """Write one scored case file for the CLI test.

    Parameters
    ----------
    path : pathlib.Path
        Destination path.

    Returns
    -------
    None
        The file is written.
    """
    payload = {
        "id": "c1",
        "kind": "reasoning",
        "scorer": "contains",
        "prompt": "hello",
        "expected": ["final answer"],
    }
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
