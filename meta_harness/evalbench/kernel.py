"""Benchmark kernel: adapter contract, campaign runner, and artifacts.

The kernel runs one paired baseline and harness campaign over a benchmark
suite, grades every task with the adapter's deterministic oracle, and writes
the citable run layout described in ``docs/benchmark-roadmap.md``. It makes
no model calls itself, so the same machinery serves offline tests and live
official runs.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from dataclasses import field
from datetime import datetime
from datetime import timezone
from pathlib import Path
from typing import Any
from typing import Protocol

from meta_harness.agent import Agent
from meta_harness.evalbench.cases import score_case
from meta_harness.evalbench.common import delta
from meta_harness.evalbench.common import error_text
from meta_harness.evalbench.common import snapshot
from meta_harness.task_evaluator import score_workspace

CITABLE_REPEATS = 5
WILSON_Z = 1.959963984540054
ARTIFACTS = (
    "hypothesis.md",
    "config.json",
    "baseline.jsonl",
    "harness.jsonl",
    "summary.json",
    "checker-output.txt",
)
OUTCOME_KEYS = (
    "answer",
    "tool_calls",
    "error",
    "elapsed",
    "prompt_tokens",
    "completion_tokens",
    "cost",
)
BASELINE_FLAGS = {
    "HARNESS_ANSWER_REVIEW": "0",
    "HARNESS_ANSWER_LEDGER": "off",
    "HARNESS_ANSWER_INVARIANTS": "off",
    "HARNESS_REQUIREMENT_CHECK": "off",
    "HARNESS_ADVERSARIAL_DRAFTS": "1",
    "HARNESS_ANSWER_TESTS": "0",
    "HARNESS_AUTO_VERIFY": "0",
    "HARNESS_TOOL_VALIDATE": "0",
    "HARNESS_TOOL_DEDUPE": "0",
    "HARNESS_DELIVERABLE_REPAIR": "0",
}


def _utc_now() -> str:
    """Return the current UTC timestamp.

    Parameters
    ----------
    None

    Returns
    -------
    str
        ISO timestamp.
    """
    return datetime.now(timezone.utc).isoformat()


@dataclass
class TaskOutcome:
    """One runner result for a single task."""

    answer: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    elapsed: float = 0.0
    prompt_tokens: float = 0.0
    completion_tokens: float = 0.0
    cost: float = 0.0


@dataclass
class GradeResult:
    """One adapter grade with its checker output."""

    passed: bool = False
    output: str = ""


@dataclass
class RunSpec:
    """Protocol inputs for one paired campaign."""

    benchmark: str
    version: str
    model: str
    repeats: int = CITABLE_REPEATS
    seed: int = 0
    timeout: float = 600.0
    commit: str = ""
    hypothesis: str = ""
    flags: dict[str, str] = field(default_factory=dict)
    created_utc: str = field(default_factory=_utc_now)

    def citable(self) -> bool:
        """Report whether the repeat count supports a cited result.

        Parameters
        ----------
        None

        Returns
        -------
        bool
            ``True`` at or above the citable repeat floor.
        """
        return self.repeats >= CITABLE_REPEATS and bool(
            self.hypothesis.strip()
        )


@dataclass
class ManifestTask:
    """One workspace task loaded from a benchmark manifest."""

    id: str
    prompt: str
    workspace: Path
    test: Path
    runner: str = "unittest"
    timeout: int = 60


class BenchmarkAdapter(Protocol):
    """Workspace contract every benchmark suite implements."""

    name: str
    version: str

    def prepare(self, task: Any, workspace: Path) -> Path:
        """Populate an empty workspace for one task run.

        Parameters
        ----------
        task : Any
            Suite-specific task record.
        workspace : pathlib.Path
            Empty scratch directory owned by the kernel.

        Returns
        -------
        pathlib.Path
            Root the runner and grader should use.
        """
        ...

    def render_prompt(self, task: Any) -> str:
        """Return the visible instruction text for one task.

        Parameters
        ----------
        task : Any
            Suite-specific task record.

        Returns
        -------
        str
            Prompt shown to the agent.
        """
        ...

    def grade(
        self, workspace: Path, task: Any, outcome: TaskOutcome
    ) -> GradeResult:
        """Score one task with a deterministic oracle.

        Parameters
        ----------
        workspace : pathlib.Path
            Root returned by ``prepare``.
        task : Any
            Suite-specific task record.
        outcome : TaskOutcome
            Runner output, including answer and tool calls.

        Returns
        -------
        GradeResult
            Whether the task passed and the checker output.
        """
        ...

    def cleanup(self, workspace: Path) -> None:
        """Release anything prepared for a task run.

        Parameters
        ----------
        workspace : pathlib.Path
            Scratch directory owned by the kernel.

        Returns
        -------
        None
            Resources are released.
        """
        ...


class CampaignRunner(Protocol):
    """One configuration's runner contract."""

    def run(self, task: Any, workspace: Path, prompt: str) -> TaskOutcome:
        """Execute one task and return its outcome.

        Parameters
        ----------
        task : Any
            Suite-specific task record.
        workspace : pathlib.Path
            Root returned by the adapter.
        prompt : str
            Visible instruction text.

        Returns
        -------
        TaskOutcome
            Answer, calls, usage, and error text.
        """
        ...


class ManifestAdapter:
    """Workspace adapter for repo manifests with hidden tests."""

    name = "manifest"
    version = "1"

    def prepare(self, task: ManifestTask, workspace: Path) -> Path:
        """Copy the task workspace into the scratch directory.

        Parameters
        ----------
        task : ManifestTask
            Task loaded from a manifest.
        workspace : pathlib.Path
            Empty scratch directory.

        Returns
        -------
        pathlib.Path
            Copied workspace root.
        """
        target = Path(workspace) / task.id
        shutil.copytree(task.workspace, target)
        return target

    def render_prompt(self, task: ManifestTask) -> str:
        """Return the task prompt from the manifest entry.

        Parameters
        ----------
        task : ManifestTask
            Task loaded from a manifest.

        Returns
        -------
        str
            Visible instruction text.
        """
        return task.prompt

    def grade(
        self, workspace: Path, task: ManifestTask, outcome: TaskOutcome
    ) -> GradeResult:
        """Run the hidden test against the prepared workspace.

        Parameters
        ----------
        workspace : pathlib.Path
            Copied workspace root.
        task : ManifestTask
            Task loaded from a manifest.
        outcome : TaskOutcome
            Runner output, used only to short-circuit errors.

        Returns
        -------
        GradeResult
            Whether the hidden test passed and its output.
        """
        if outcome.error:
            return GradeResult(False, outcome.error)
        passed, output = score_workspace(
            workspace, task.test, task.runner, task.timeout
        )
        return GradeResult(bool(passed), str(output))

    def cleanup(self, workspace: Path) -> None:
        """Remove the scratch directory and its copy.

        Parameters
        ----------
        workspace : pathlib.Path
            Scratch directory owned by the kernel.

        Returns
        -------
        None
            The directory is removed when present.
        """
        shutil.rmtree(workspace, ignore_errors=True)


class CaseAdapter:
    """Adapter over in-memory evalbench cases with deterministic scoring."""

    name = "cases"
    version = "1"

    def __init__(self, cases: list[Any]) -> None:
        """Store the case list for adapter identity and metadata.

        Parameters
        ----------
        cases : list[Any]
            Benchmark cases.

        Returns
        -------
        None
            The adapter is ready.
        """
        self.cases = list(cases)

    def prepare(self, task: Any, workspace: Path) -> Path:
        """Return the scratch directory for a case run.

        Parameters
        ----------
        task : Any
            Benchmark case.
        workspace : pathlib.Path
            Empty scratch directory.

        Returns
        -------
        pathlib.Path
            The same scratch directory.
        """
        return Path(workspace)

    def render_prompt(self, task: Any) -> str:
        """Return the case prompt.

        Parameters
        ----------
        task : Any
            Benchmark case.

        Returns
        -------
        str
            Prompt text.
        """
        return task.prompt

    def grade(
        self, workspace: Path, task: Any, outcome: TaskOutcome
    ) -> GradeResult:
        """Score the case answer and executed tool calls.

        Parameters
        ----------
        workspace : pathlib.Path
            Scratch directory, unused.
        task : Any
            Benchmark case.
        outcome : TaskOutcome
            Runner output.

        Returns
        -------
        GradeResult
            Whether the deterministic scorer passed.
        """
        if outcome.error:
            return GradeResult(False, outcome.error)
        passed = score_case(task, outcome.answer, outcome.tool_calls)
        return GradeResult(bool(passed))

    def cleanup(self, workspace: Path) -> None:
        """Leave scratch cleanup to the kernel.

        Parameters
        ----------
        workspace : pathlib.Path
            Scratch directory owned by the kernel.

        Returns
        -------
        None
            Nothing is removed here.
        """
        return None


class CaseRunner:
    """Adapt an evalbench case runner to the campaign runner contract."""

    def __init__(self, runner: Any) -> None:
        """Store the underlying case runner or runner factory.

        Parameters
        ----------
        runner : Any
            Runner exposing ``run_case``, or a factory accepting the
            workspace root and returning such a runner.

        Returns
        -------
        None
            The wrapper is ready.
        """
        self.runner = runner

    def run(self, task: Any, workspace: Path, prompt: str) -> TaskOutcome:
        """Run one case and convert its record to an outcome.

        Parameters
        ----------
        task : Any
            Benchmark case.
        workspace : pathlib.Path
            Scratch directory passed to a runner factory.
        prompt : str
            Prompt text, unused.

        Returns
        -------
        TaskOutcome
            Answer, calls, usage, and error text.
        """
        runner = self._runner_for(workspace)
        return _outcome_of(runner.run_case(_case_of(task)))

    def _runner_for(self, workspace: Path) -> Any:
        """Resolve the runner for one workspace.

        Parameters
        ----------
        workspace : pathlib.Path
            Scratch directory.

        Returns
        -------
        Any
            Fixed runner or a factory-built runner rooted at the workspace.
        """
        return self.runner(workspace) if callable(self.runner) else self.runner


class WorkspaceRunner:
    """Run a workspace task with the full agent loop."""

    def __init__(
        self,
        client: Any,
        max_turns: int = 12,
        flags: dict[str, str] | None = None,
        web_enabled: bool = False,
    ) -> None:
        """Store the client, turn limit, flag overrides, and web policy.

        Parameters
        ----------
        client : Any
            Model client exposing ``chat`` or ``complete``.
        max_turns : int
            Maximum agent turns.
        flags : dict[str, str] or None
            Environment overrides applied for the duration of one run.
        web_enabled : bool
            Advertise web and browser tools.

        Returns
        -------
        None
            The runner is ready.
        """
        self.client = client
        self.max_turns = max_turns
        self.flags = dict(flags or {})
        self.web_enabled = web_enabled

    def run(self, task: Any, workspace: Path, prompt: str) -> TaskOutcome:
        """Run one workspace task inside its prepared root.

        Parameters
        ----------
        task : Any
            Suite task, unused beyond prompt selection.
        workspace : pathlib.Path
            Prepared workspace root.
        prompt : str
            Visible instruction text.

        Returns
        -------
        TaskOutcome
            Answer, calls, usage, and error text.
        """
        before = snapshot(self.client)
        started = time.monotonic()
        try:
            return self._execute(workspace, prompt, before, started)
        except Exception as exc:
            return TaskOutcome(error=error_text(exc))

    def _execute(
        self,
        workspace: Path,
        prompt: str,
        before: dict[str, float],
        started: float,
    ) -> TaskOutcome:
        """Run the scoped agent loop and build its outcome.

        Parameters
        ----------
        workspace : pathlib.Path
            Prepared workspace root.
        prompt : str
            Visible instruction text.
        before : dict[str, float]
            Client usage before the run.
        started : float
            Monotonic start time.

        Returns
        -------
        TaskOutcome
            Answer, calls, usage, and elapsed time.
        """
        with _flag_scope(self.flags):
            agent = self._agent(workspace)
            answer = agent.run(prompt)
        return _agent_outcome(agent, answer, before, started)

    def _agent(self, workspace: Path) -> Agent:
        """Build one agent rooted at the prepared workspace.

        Parameters
        ----------
        workspace : pathlib.Path
            Prepared workspace root.

        Returns
        -------
        Agent
            Agent sharing the campaign client.
        """
        return Agent(
            root=workspace,
            client=self.client,
            max_turns=self.max_turns,
            web_enabled=self.web_enabled,
        )


def _agent_outcome(
    agent: Agent, answer: str, before: dict[str, float], started: float
) -> TaskOutcome:
    """Convert a finished agent run into a task outcome.

    Parameters
    ----------
    agent : Agent
        Finished agent.
    answer : str
        Final answer text.
    before : dict[str, float]
        Client usage before the run.
    started : float
        Monotonic start time.

    Returns
    -------
    TaskOutcome
        Answer, calls, elapsed, and usage.
    """
    usage = delta(before, snapshot(agent.client))
    fields = {
        "answer": answer,
        "tool_calls": _agent_calls(agent),
        "elapsed": time.monotonic() - started,
    }
    fields.update(_usage_fields(usage))
    return TaskOutcome(**fields)


def _usage_fields(usage: dict[str, float]) -> dict[str, float]:
    """Select the usage fields carried by a task outcome.

    Parameters
    ----------
    usage : dict[str, float]
        Client usage deltas.

    Returns
    -------
    dict[str, float]
        Token and cost values keyed by outcome field.
    """
    return {
        "prompt_tokens": usage.get("prompt_tokens", 0.0),
        "completion_tokens": usage.get("completion_tokens", 0.0),
        "cost": usage.get("cost", 0.0),
    }


def _agent_calls(agent: Agent) -> list[dict[str, Any]]:
    """Collect executed tool calls from agent messages.

    Parameters
    ----------
    agent : Agent
        The finished agent run.

    Returns
    -------
    list[dict[str, Any]]
        Raw tool calls in message order.
    """
    calls: list[dict[str, Any]] = []
    for message in agent.messages:
        if message.get("role") == "assistant":
            calls.extend(message.get("tool_calls") or [])
    return calls


@contextmanager
def _flag_scope(flags: dict[str, str]):
    """Temporarily apply environment overrides.

    Parameters
    ----------
    flags : dict[str, str]
        Environment names and values to apply.

    Returns
    -------
    None
        The overrides are active for the block.
    """
    saved = {name: os.environ.get(name) for name in flags}
    os.environ.update(flags)
    try:
        yield
    finally:
        _restore(saved)


def _restore(saved: dict[str, str | None]) -> None:
    """Restore environment values captured by a flag scope.

    Parameters
    ----------
    saved : dict[str, str or None]
        Name to previous value, or ``None`` when absent.

    Returns
    -------
    None
        The environment is restored.
    """
    for name, value in saved.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


def load_manifest_tasks(path: Path | str) -> list[ManifestTask]:
    """Load workspace tasks from a manifest JSON file.

    Parameters
    ----------
    path : pathlib.Path or str
        Manifest path, relative entries resolve beside it.

    Returns
    -------
    list[ManifestTask]
        Validated tasks in file order.

    Raises
    ------
    ValueError
        When the manifest is not a list or an entry is incomplete.
    """
    source = Path(path)
    records = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError("manifest must contain a list of entries")
    return [
        _manifest_task(source.parent, item, n)
        for n, item in enumerate(records, 1)
    ]


def _manifest_task(
    base: Path, item: dict[str, Any], index: int
) -> ManifestTask:
    """Convert one manifest entry into a task.

    Parameters
    ----------
    base : pathlib.Path
        Directory the manifest paths are relative to.
    item : dict[str, Any]
        One manifest entry.
    index : int
        One-based entry position.

    Returns
    -------
    ManifestTask
        Validated task record.
    """
    required = ("id", "workspace", "test", "prompt")
    missing = [key for key in required if not item.get(key)]
    if missing:
        raise ValueError(f"entry {index}: missing {', '.join(missing)}")
    return _task_fields(base, item)


def _task_fields(base: Path, item: dict[str, Any]) -> ManifestTask:
    """Build a task from a complete manifest entry.

    Parameters
    ----------
    base : pathlib.Path
        Directory the manifest paths are relative to.
    item : dict[str, Any]
        Complete manifest entry.

    Returns
    -------
    ManifestTask
        Task record with resolved paths.
    """
    return ManifestTask(
        id=str(item["id"]),
        prompt=str(item["prompt"]),
        workspace=base / str(item["workspace"]),
        test=base / str(item["test"]),
        runner=str(item.get("runner", "unittest")),
        timeout=int(item.get("timeout", 60)),
    )


def run_campaign(
    adapter: BenchmarkAdapter,
    tasks: list[Any],
    baseline_runner: CampaignRunner,
    harness_runner: CampaignRunner,
    spec: RunSpec,
    out: Path | str,
) -> dict[str, Any]:
    """Run one paired campaign and write the citable artifacts.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    tasks : list[Any]
        Suite tasks.
    baseline_runner : CampaignRunner
        Raw-model configuration.
    harness_runner : CampaignRunner
        Harness configuration.
    spec : RunSpec
        Protocol inputs.
    out : pathlib.Path or str
        Artifact directory.

    Returns
    -------
    dict[str, Any]
        Campaign summary.

    Raises
    ------
    ValueError
        When the repeat count is below one.
    """
    if spec.repeats < 1:
        raise ValueError("repeats must be at least 1")
    target = _checked_target(out, adapter, spec)
    context = (adapter, tasks, baseline_runner, harness_runner, spec, target)
    baseline, harness = _config_pairs(*context)
    summary = build_summary(spec, baseline, harness)
    write_artifacts(target, adapter, spec, baseline, harness, summary)
    return summary


def _checked_target(
    out: Path | str, adapter: BenchmarkAdapter, spec: RunSpec
) -> Path:
    """Return a validated artifact directory.

    Parameters
    ----------
    out : pathlib.Path or str
        Artifact directory.
    adapter : BenchmarkAdapter
        Suite adapter.
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    pathlib.Path
        The validated directory.
    """
    target = Path(out)
    _check_resume(target, adapter, spec)
    return target


def _config_pairs(
    adapter: BenchmarkAdapter,
    tasks: list[Any],
    baseline_runner: CampaignRunner,
    harness_runner: CampaignRunner,
    spec: RunSpec,
    out: Path,
) -> tuple[list, list]:
    """Run both configurations and return their records.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    tasks : list[Any]
        Suite tasks.
    baseline_runner : CampaignRunner
        Raw-model configuration.
    harness_runner : CampaignRunner
        Harness configuration.
    spec : RunSpec
        Protocol inputs.
    out : pathlib.Path
        Artifact directory.

    Returns
    -------
    tuple[list, list]
        Baseline and harness records.
    """
    baseline = _run_config(
        adapter, tasks, baseline_runner, spec, "baseline", out
    )
    harness = _run_config(adapter, tasks, harness_runner, spec, "harness", out)
    return baseline, harness


def _check_resume(out: Path, adapter: BenchmarkAdapter, spec: RunSpec) -> None:
    """Reject an artifact directory pinned to a different run.

    Parameters
    ----------
    out : pathlib.Path
        Artifact directory.
    adapter : BenchmarkAdapter
        Suite adapter.
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    None
        The directory is new or belongs to the same run.

    Raises
    ------
    ValueError
        When the pinned configuration differs.
    """
    path = out / "config.json"
    if not path.exists():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    for key, value in _resume_fields(adapter, spec).items():
        if data.get(key) != value:
            raise ValueError("artifact directory belongs to a different run")


def _resume_fields(adapter: BenchmarkAdapter, spec: RunSpec) -> dict[str, Any]:
    """Return the fields that identify a resumable run.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    dict[str, Any]
        Pinned field values.
    """
    return {
        "benchmark": spec.benchmark,
        "version": spec.version,
        "model": spec.model,
        "repeats": spec.repeats,
        "adapter": adapter.name,
        "adapter_version": adapter.version,
    }


def _run_config(
    adapter: BenchmarkAdapter,
    tasks: list[Any],
    runner: CampaignRunner,
    spec: RunSpec,
    label: str,
    out: Path,
) -> list[dict[str, Any]]:
    """Run every missing task repeat for one configuration.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    tasks : list[Any]
        Suite tasks.
    runner : CampaignRunner
        Configuration runner.
    spec : RunSpec
        Protocol inputs.
    label : str
        Configuration name.
    out : pathlib.Path
        Artifact directory holding the resume journal.

    Returns
    -------
    list[dict[str, Any]]
        One record per task and repeat.
    """
    path = _journal_path(out, label)
    records = _load_records(path)
    done = _completed(records)
    for index in range(1, spec.repeats + 1):
        added = _run_repeat(adapter, tasks, runner, label, index, done, path)
        records.extend(added)
    return records


def _run_repeat(
    adapter: BenchmarkAdapter,
    tasks: list[Any],
    runner: CampaignRunner,
    label: str,
    index: int,
    done: set[tuple],
    path: Path,
) -> list[dict[str, Any]]:
    """Run one repeat and journal each new record.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    tasks : list[Any]
        Suite tasks.
    runner : CampaignRunner
        Configuration runner.
    label : str
        Configuration name.
    index : int
        One-based repeat number.
    done : set[tuple]
        Completed task and repeat pairs.
    path : pathlib.Path
        Journal path.

    Returns
    -------
    list[dict[str, Any]]
        New records for this repeat.
    """
    added = []
    for task in tasks:
        record = _missing_record(adapter, task, runner, label, index, done)
        if record is None:
            continue
        added.append(record)
        _append_record(path, record)
    return added


def _journal_path(out: Path, label: str) -> Path:
    """Return the incremental journal path for one configuration.

    Parameters
    ----------
    out : pathlib.Path
        Artifact directory.
    label : str
        Configuration name.

    Returns
    -------
    pathlib.Path
        Journal path.
    """
    return out / f"{label}.jsonl"


def _load_records(path: Path) -> list[dict[str, Any]]:
    """Read completed records, tolerating a partial final line.

    Parameters
    ----------
    path : pathlib.Path
        Journal path.

    Returns
    -------
    list[dict[str, Any]]
        Parsed records.
    """
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        record = _parse_record(line)
        if record is not None:
            records.append(record)
    return records


def _parse_record(line: str) -> dict[str, Any] | None:
    """Parse one journal line.

    Parameters
    ----------
    line : str
        Serialized record.

    Returns
    -------
    dict[str, Any] or None
        Parsed record, or None for an empty or partial line.
    """
    if not line.strip():
        return None
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        return None


def _completed(records: list[dict[str, Any]]) -> set[tuple]:
    """Return completed task and repeat pairs.

    Parameters
    ----------
    records : list[dict[str, Any]]
        Journal records.

    Returns
    -------
    set[tuple]
        Completed keys.
    """
    return {
        (str(record.get("task_id", "")), int(record.get("repeat", 0)))
        for record in records
    }


def _missing_record(
    adapter: BenchmarkAdapter,
    task: Any,
    runner: CampaignRunner,
    label: str,
    index: int,
    done: set[tuple],
):
    """Run one task repeat unless the journal already has it.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    task : Any
        Suite task.
    runner : CampaignRunner
        Configuration runner.
    label : str
        Configuration name.
    index : int
        One-based repeat number.
    done : set[tuple]
        Completed task and repeat pairs.

    Returns
    -------
    dict[str, Any] or None
        New record, or None when the pair is complete.
    """
    key = (str(getattr(task, "id", "")), index)
    if key in done:
        return None
    return _run_one(adapter, task, runner, label, index)


def _append_record(path: Path, record: dict[str, Any]) -> None:
    """Append one record to a journal and flush it.

    Parameters
    ----------
    path : pathlib.Path
        Journal path.
    record : dict[str, Any]
        Run record.

    Returns
    -------
    None
        The record is durable before the next task starts.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, default=str) + "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()


def _run_one(
    adapter: BenchmarkAdapter,
    task: Any,
    runner: CampaignRunner,
    label: str,
    index: int,
) -> dict[str, Any]:
    """Run one task in an isolated scratch workspace.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    task : Any
        Suite task.
    runner : CampaignRunner
        Configuration runner.
    label : str
        Configuration name.
    index : int
        One-based repeat number.

    Returns
    -------
    dict[str, Any]
        Run record.
    """
    prompt = adapter.render_prompt(task)
    outcome, grade = _in_workspace(adapter, task, runner, prompt)
    return _record(task, label, index, outcome, grade)


def _in_workspace(
    adapter: BenchmarkAdapter,
    task: Any,
    runner: CampaignRunner,
    prompt: str,
) -> tuple[TaskOutcome, GradeResult]:
    """Create, run, grade, and release one scratch workspace.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    task : Any
        Suite task.
    runner : CampaignRunner
        Configuration runner.
    prompt : str
        Visible instruction text.

    Returns
    -------
    tuple[TaskOutcome, GradeResult]
        Runner outcome and grade.
    """
    with tempfile.TemporaryDirectory(prefix="savrenai-task-") as directory:
        return _workspace_run(adapter, task, runner, prompt, Path(directory))


def _workspace_run(
    adapter: BenchmarkAdapter,
    task: Any,
    runner: CampaignRunner,
    prompt: str,
    base: Path,
) -> tuple[TaskOutcome, GradeResult]:
    """Prepare a workspace, run one task, grade it, and clean up.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    task : Any
        Suite task.
    runner : CampaignRunner
        Configuration runner.
    prompt : str
        Visible instruction text.
    base : pathlib.Path
        Scratch directory.

    Returns
    -------
    tuple[TaskOutcome, GradeResult]
        Runner outcome and grade.
    """
    root, error = _prepare(adapter, task, base)
    if error:
        _safe_cleanup(adapter, base)
        return TaskOutcome(error=error), GradeResult(False, error)
    outcome = _safe_run(runner, task, root, prompt)
    grade = _safe_grade(adapter, root, task, outcome)
    _safe_cleanup(adapter, base)
    return outcome, grade


def _prepare(
    adapter: BenchmarkAdapter, task: Any, base: Path
) -> tuple[Path, str]:
    """Prepare one workspace and capture failures.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    task : Any
        Suite task.
    base : pathlib.Path
        Scratch directory.

    Returns
    -------
    tuple[pathlib.Path, str]
        Workspace root and error text, empty on success.
    """
    try:
        return adapter.prepare(task, base), ""
    except Exception as exc:
        return base, error_text(exc)


def _safe_run(
    runner: CampaignRunner, task: Any, root: Path, prompt: str
) -> TaskOutcome:
    """Run one task and convert failures into an outcome.

    Parameters
    ----------
    runner : CampaignRunner
        Configuration runner.
    task : Any
        Suite task.
    root : pathlib.Path
        Workspace root.
    prompt : str
        Visible instruction text.

    Returns
    -------
    TaskOutcome
        Runner outcome, or a failed outcome.
    """
    try:
        return runner.run(task, root, prompt)
    except Exception as exc:
        return TaskOutcome(error=error_text(exc))


def _safe_grade(
    adapter: BenchmarkAdapter,
    root: Path,
    task: Any,
    outcome: TaskOutcome,
) -> GradeResult:
    """Grade one task and treat grader failures as a failed task.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    root : pathlib.Path
        Workspace root.
    task : Any
        Suite task.
    outcome : TaskOutcome
        Runner outcome.

    Returns
    -------
    GradeResult
        Grade with checker output, failed on any grader error.
    """
    try:
        return adapter.grade(root, task, outcome)
    except Exception as exc:
        return GradeResult(False, error_text(exc))


def _safe_cleanup(adapter: BenchmarkAdapter, base: Path) -> None:
    """Release one workspace and ignore cleanup failures.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    base : pathlib.Path
        Scratch directory.

    Returns
    -------
    None
        Cleanup failures are ignored.
    """
    try:
        adapter.cleanup(base)
    except Exception:
        return None


def _record(
    task: Any,
    label: str,
    index: int,
    outcome: TaskOutcome,
    grade: GradeResult,
) -> dict[str, Any]:
    """Build one run record.

    Parameters
    ----------
    task : Any
        Suite task.
    label : str
        Configuration name.
    index : int
        One-based repeat number.
    outcome : TaskOutcome
        Runner outcome.
    grade : GradeResult
        Grade and checker output.

    Returns
    -------
    dict[str, Any]
        Run record.
    """
    payload = {"task_id": str(getattr(task, "id", "")), "config": label}
    payload.update({"repeat": index, "passed": bool(grade.passed)})
    payload.update(_outcome_fields(outcome))
    payload["checker_output"] = grade.output[:400]
    return payload


def _outcome_fields(outcome: TaskOutcome) -> dict[str, Any]:
    """Render the outcome fields of a run record.

    Parameters
    ----------
    outcome : TaskOutcome
        Runner outcome.

    Returns
    -------
    dict[str, Any]
        Answer, calls, error, and usage fields.
    """
    payload = {key: getattr(outcome, key) for key in OUTCOME_KEYS}
    payload["elapsed"] = round(outcome.elapsed, 3)
    return payload


def _case_of(task: Any) -> Any:
    """Unwrap a suite task that carries an evalbench case.

    Parameters
    ----------
    task : Any
        Case or a wrapper exposing a ``case`` attribute.

    Returns
    -------
    Any
        Underlying evalbench case.
    """
    return getattr(task, "case", task)


def _outcome_of(record: dict[str, Any]) -> TaskOutcome:
    """Convert an evalbench run record into a task outcome.

    Parameters
    ----------
    record : dict[str, Any]
        Scored run record.

    Returns
    -------
    TaskOutcome
        Outcome with answer, calls, and usage.
    """
    return TaskOutcome(**_record_outcome(record))


def _record_outcome(record: dict[str, Any]) -> dict[str, Any]:
    """Extract outcome fields from an evalbench record.

    Parameters
    ----------
    record : dict[str, Any]
        Scored run record.

    Returns
    -------
    dict[str, Any]
        Values keyed by outcome field.
    """
    defaults = {"answer": "", "tool_calls": [], "error": ""}
    payload = {
        key: record.get(key, defaults.get(key, 0.0)) for key in OUTCOME_KEYS
    }
    payload["tool_calls"] = list(payload["tool_calls"] or [])
    return payload


def rate_stats(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate one configuration's records into protocol statistics.

    Parameters
    ----------
    records : list[dict[str, Any]]
        Run records.

    Returns
    -------
    dict[str, Any]
        Mean, min, max, and Wilson interval over per-task fractions.
    """
    fractions = _task_fractions(records)
    values = list(fractions.values())
    stats = _value_stats(values)
    stats["runs"] = len({record.get("repeat") for record in records})
    stats["tasks"] = len(values)
    stats["passed"] = sum(1 for record in records if record.get("passed"))
    return stats


def _task_fractions(records: list[dict[str, Any]]) -> dict[str, float]:
    """Average each task's pass outcome across repeats.

    Parameters
    ----------
    records : list[dict[str, Any]]
        Run records.

    Returns
    -------
    dict[str, float]
        Task id to mean pass fraction.
    """
    totals: dict[str, list[float]] = {}
    for record in records:
        key = str(record.get("task_id", ""))
        totals.setdefault(key, []).append(1.0 if record.get("passed") else 0.0)
    return {key: _mean(values) for key, values in totals.items()}


def _value_stats(values: list[float]) -> dict[str, Any]:
    """Summarize per-task fractions.

    Parameters
    ----------
    values : list[float]
        Fractions between zero and one.

    Returns
    -------
    dict[str, Any]
        Mean, min, max, and Wilson interval.
    """
    low, high = wilson_interval(sum(values), len(values))
    return {
        "mean": round(_mean(values), 4),
        "min": round(min(values), 4) if values else 0.0,
        "max": round(max(values), 4) if values else 0.0,
        "wilson_low": round(low, 4),
        "wilson_high": round(high, 4),
    }


def _mean(values: list[float]) -> float:
    """Return the arithmetic mean, or zero when empty.

    Parameters
    ----------
    values : list[float]
        Numeric values.

    Returns
    -------
    float
        Mean value.
    """
    return sum(values) / len(values) if values else 0.0


def wilson_interval(
    successes: float, total: int, z: float = WILSON_Z
) -> tuple[float, float]:
    """Return a two-sided Wilson score interval.

    Parameters
    ----------
    successes : float
        Passing count, possibly fractional.
    total : int
        Sample count.
    z : float
        Normal quantile.

    Returns
    -------
    tuple[float, float]
        Lower and upper bounds, both clamped to the unit interval.
    """
    if not total:
        return (0.0, 0.0)
    return _wilson_bounds(float(successes), int(total), z)


def _wilson_bounds(
    successes: float, total: int, z: float
) -> tuple[float, float]:
    """Compute both Wilson bounds for a positive sample.

    Parameters
    ----------
    successes : float
        Passing count.
    total : int
        Sample count.
    z : float
        Normal quantile.

    Returns
    -------
    tuple[float, float]
        Lower and upper bounds.
    """
    rate = successes / total
    denominator = 1.0 + z * z / total
    center = (rate + z * z / (2.0 * total)) / denominator
    margin = _wilson_margin(rate, total, z) / denominator
    return (max(0.0, center - margin), min(1.0, center + margin))


def _wilson_margin(rate: float, total: int, z: float) -> float:
    """Return the unnormalized Wilson half-width.

    Parameters
    ----------
    rate : float
        Observed rate.
    total : int
        Sample count.
    z : float
        Normal quantile.

    Returns
    -------
    float
        Half-width numerator.
    """
    variance = rate * (1.0 - rate) / total + z * z / (4.0 * total * total)
    return z * math.sqrt(variance)


def paired_delta(
    baseline: list[dict[str, Any]], harness: list[dict[str, Any]]
) -> dict[str, Any]:
    """Compare per-task fractions between the two configurations.

    Parameters
    ----------
    baseline : list[dict[str, Any]]
        Baseline records.
    harness : list[dict[str, Any]]
        Harness records.

    Returns
    -------
    dict[str, Any]
        Mean delta, spread, and win, loss, and tie counts.
    """
    base = _task_fractions(baseline)
    ring = _task_fractions(harness)
    keys = [key for key in base if key in ring]
    deltas = [ring[key] - base[key] for key in keys]
    return _delta_stats(deltas)


def _delta_stats(deltas: list[float]) -> dict[str, Any]:
    """Summarize paired task deltas.

    Parameters
    ----------
    deltas : list[float]
        Harness-minus-baseline fractions.

    Returns
    -------
    dict[str, Any]
        Mean delta, spread, and outcome counts.
    """
    payload = {
        "tasks": len(deltas),
        "mean": round(_mean(deltas), 4),
        "min": round(min(deltas), 4) if deltas else 0.0,
        "max": round(max(deltas), 4) if deltas else 0.0,
    }
    payload.update(_outcome_counts(deltas))
    return payload


def _outcome_counts(deltas: list[float]) -> dict[str, int]:
    """Count paired wins, losses, and ties.

    Parameters
    ----------
    deltas : list[float]
        Harness-minus-baseline fractions.

    Returns
    -------
    dict[str, int]
        Outcome counts.
    """
    wins = sum(1 for delta in deltas if delta > 0.0)
    losses = sum(1 for delta in deltas if delta < 0.0)
    ties = sum(1 for delta in deltas if delta == 0.0)
    return {"wins": wins, "losses": losses, "ties": ties}


def build_summary(
    spec: RunSpec,
    baseline: list[dict[str, Any]],
    harness: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build the campaign summary payload.

    Parameters
    ----------
    spec : RunSpec
        Protocol inputs.
    baseline : list[dict[str, Any]]
        Baseline records.
    harness : list[dict[str, Any]]
        Harness records.

    Returns
    -------
    dict[str, Any]
        Benchmark metadata, rates, paired delta, and cost.
    """
    payload = _spec_payload(spec)
    payload["baseline"] = rate_stats(baseline)
    payload["harness"] = rate_stats(harness)
    payload["paired"] = paired_delta(baseline, harness)
    payload["cost"] = _cost_stats(baseline, harness)
    return payload


def _spec_payload(spec: RunSpec) -> dict[str, Any]:
    """Render the protocol metadata of a campaign.

    Parameters
    ----------
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    dict[str, Any]
        Benchmark, model, seed, commit, and citation state.
    """
    payload = {"benchmark": spec.benchmark, "version": spec.version}
    payload.update(_spec_run(spec))
    payload.update(_spec_state(spec))
    return payload


def _spec_run(spec: RunSpec) -> dict[str, Any]:
    """Render the run fields of a specification.

    Parameters
    ----------
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    dict[str, Any]
        Model, repeat, seed, timeout, commit, and hypothesis fields.
    """
    return {
        "model": spec.model,
        "repeats": spec.repeats,
        "seed": spec.seed,
        "timeout": spec.timeout,
        "commit": spec.commit,
        "hypothesis": spec.hypothesis,
    }


def _spec_state(spec: RunSpec) -> dict[str, Any]:
    """Render the citation state of a specification.

    Parameters
    ----------
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    dict[str, Any]
        Flags, creation time, and citation flag.
    """
    return {
        "flags": dict(spec.flags),
        "created_utc": spec.created_utc,
        "citable": spec.citable(),
    }


def _cost_stats(
    baseline: list[dict[str, Any]], harness: list[dict[str, Any]]
) -> dict[str, Any]:
    """Aggregate token and cost usage for both configurations.

    Parameters
    ----------
    baseline : list[dict[str, Any]]
        Baseline records.
    harness : list[dict[str, Any]]
        Harness records.

    Returns
    -------
    dict[str, Any]
        Per-configuration usage and harness-minus-baseline deltas.
    """
    base = _usage(baseline)
    ring = _usage(harness)
    delta = {key: round(ring[key] - base[key], 6) for key in base}
    return {"baseline": base, "harness": ring, "delta": delta}


def _usage(records: list[dict[str, Any]]) -> dict[str, float]:
    """Sum usage fields over one configuration's records.

    Parameters
    ----------
    records : list[dict[str, Any]]
        Run records.

    Returns
    -------
    dict[str, float]
        Token, cost, and elapsed totals.
    """
    keys = ("prompt_tokens", "completion_tokens", "cost", "elapsed")
    return {
        key: round(sum(float(r.get(key, 0.0)) for r in records), 6)
        for key in keys
    }


def exit_gate(
    summary: dict[str, Any],
    min_delta: float = 0.0,
    max_cost: float | None = None,
) -> dict[str, Any]:
    """Evaluate a campaign summary against a pre-registered gate.

    Parameters
    ----------
    summary : dict[str, Any]
        Campaign summary.
    min_delta : float
        Required mean paired delta.
    max_cost : float or None
        Optional harness cost ceiling.

    Returns
    -------
    dict[str, Any]
        Individual checks and an overall pass flag.
    """
    checks = {"citable": bool(summary.get("citable", False))}
    checks["delta"] = summary["paired"]["mean"] >= min_delta
    checks["cost"] = _cost_within(summary, max_cost)
    checks["passed"] = all(checks.values())
    return checks


def _cost_within(summary: dict[str, Any], max_cost: float | None) -> bool:
    """Check the optional harness cost ceiling.

    Parameters
    ----------
    summary : dict[str, Any]
        Campaign summary.
    max_cost : float or None
        Ceiling, or ``None`` for no ceiling.

    Returns
    -------
    bool
        Whether the harness cost is within the ceiling.
    """
    if max_cost is None:
        return True
    return summary["cost"]["harness"]["cost"] <= max_cost


def write_artifacts(
    out: Path | str,
    adapter: BenchmarkAdapter,
    spec: RunSpec,
    baseline: list[dict[str, Any]],
    harness: list[dict[str, Any]],
    summary: dict[str, Any],
) -> None:
    """Write the six citable run artifacts.

    Parameters
    ----------
    out : pathlib.Path or str
        Artifact directory.
    adapter : BenchmarkAdapter
        Suite adapter.
    spec : RunSpec
        Protocol inputs.
    baseline : list[dict[str, Any]]
        Baseline records.
    harness : list[dict[str, Any]]
        Harness records.
    summary : dict[str, Any]
        Campaign summary.

    Returns
    -------
    None
        The artifact directory is written.
    """
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    _write_metadata(target, adapter, spec)
    _write_records(target, baseline, harness, summary)


def _write_metadata(
    target: Path, adapter: BenchmarkAdapter, spec: RunSpec
) -> None:
    """Write the hypothesis and pinned configuration artifacts.

    Parameters
    ----------
    target : pathlib.Path
        Artifact directory.
    adapter : BenchmarkAdapter
        Suite adapter.
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    None
        Both files are written.
    """
    _write_text(target / "hypothesis.md", hypothesis_text(spec))
    _write_json(target / "config.json", config_payload(adapter, spec))


def _write_records(
    target: Path,
    baseline: list[dict[str, Any]],
    harness: list[dict[str, Any]],
    summary: dict[str, Any],
) -> None:
    """Write the run records, summary, and checker output.

    Parameters
    ----------
    target : pathlib.Path
        Artifact directory.
    baseline : list[dict[str, Any]]
        Baseline records.
    harness : list[dict[str, Any]]
        Harness records.
    summary : dict[str, Any]
        Campaign summary.

    Returns
    -------
    None
        The record files are written.
    """
    _write_jsonl(target / "baseline.jsonl", baseline)
    _write_jsonl(target / "harness.jsonl", harness)
    _write_json(target / "summary.json", summary)
    data = baseline + harness
    _write_text(target / "checker-output.txt", checker_text(summary, data))


def hypothesis_text(spec: RunSpec) -> str:
    """Render the pre-registered hypothesis document.

    Parameters
    ----------
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    str
        Markdown hypothesis text.
    """
    head = _hypothesis_head(spec)
    tail = _hypothesis_tail(spec)
    return "\n".join(head + tail) + "\n"


def _hypothesis_head(spec: RunSpec) -> list[str]:
    """Render the leading hypothesis lines.

    Parameters
    ----------
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    list[str]
        Title and benchmark lines.
    """
    title = "# Hypothesis"
    benchmark = f"Benchmark: {spec.benchmark} {spec.version}"
    axis = f"Axis: {spec.flags.get('axis', 'unspecified')}"
    statement = f"Hypothesis: {spec.hypothesis or 'unspecified'}"
    return [title, "", benchmark, axis, statement, ""]


def _hypothesis_tail(spec: RunSpec) -> list[str]:
    """Render the trailing hypothesis lines.

    Parameters
    ----------
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    list[str]
        Model, repeat, oracle, and failure-condition lines.
    """
    model = f"Model: {spec.model}   Repeats: {spec.repeats}"
    timeout = f"Timeout: {spec.timeout:g} seconds   Seed: {spec.seed}"
    oracle = "Measured by: adapter deterministic oracle"
    failure = "Failure condition: paired delta below the registered floor"
    return [model, timeout, oracle, failure]


def config_payload(adapter: BenchmarkAdapter, spec: RunSpec) -> dict[str, Any]:
    """Render the pinned configuration artifact.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.
    spec : RunSpec
        Protocol inputs.

    Returns
    -------
    dict[str, Any]
        Pinned benchmark and run configuration.
    """
    payload = _spec_payload(spec)
    payload.update(_adapter_payload(adapter))
    payload["citable_repeats"] = CITABLE_REPEATS
    return payload


def _adapter_payload(adapter: BenchmarkAdapter) -> dict[str, Any]:
    """Render adapter identity and any declared suite configuration.

    Parameters
    ----------
    adapter : BenchmarkAdapter
        Suite adapter.

    Returns
    -------
    dict[str, Any]
        Adapter name, version, and optional configuration.
    """
    payload = {"adapter": adapter.name, "adapter_version": adapter.version}
    extra = getattr(adapter, "config", None)
    if extra:
        payload["adapter_config"] = extra
    return payload


def checker_text(
    summary: dict[str, Any], records: list[dict[str, Any]]
) -> str:
    """Render the human-readable checker summary.

    Parameters
    ----------
    summary : dict[str, Any]
        Campaign summary.
    records : list[dict[str, Any]]
        Every baseline and harness run record.

    Returns
    -------
    str
        Checker output text.
    """
    base = summary["baseline"]
    ring = summary["harness"]
    lines = [f"benchmark {summary['benchmark']} {summary['version']}"]
    lines.append(_rate_line("baseline", base))
    lines.append(_rate_line("harness", ring))
    lines.append(f"paired delta {summary['paired']['mean']:+.4f}")
    lines.extend(_record_lines(records))
    return "\n".join(lines) + "\n"


def _record_lines(records: list[dict[str, Any]]) -> list[str]:
    """Render one checker line per run record.

    Parameters
    ----------
    records : list[dict[str, Any]]
        Run records.

    Returns
    -------
    list[str]
        Checker lines.
    """
    return [_record_line(record) for record in records]


def _record_line(record: dict[str, Any]) -> str:
    """Render one run record's checker line.

    Parameters
    ----------
    record : dict[str, Any]
        Run record.

    Returns
    -------
    str
        One checker output line.
    """
    output = str(record.get("checker_output") or "")
    detail = output.replace("\n", " ")[:120]
    head = f"{record['config']} {record['task_id']}"
    state = f"repeat {record['repeat']} passed={record['passed']}"
    return f"{head} {state} {detail}".rstrip()


def _rate_line(label: str, stats: dict[str, Any]) -> str:
    """Render one configuration's rate line.

    Parameters
    ----------
    label : str
        Configuration name.
    stats : dict[str, Any]
        Rate statistics.

    Returns
    -------
    str
        One checker output line.
    """
    low = stats["wilson_low"]
    high = stats["wilson_high"]
    mean = stats["mean"]
    return f"{label} mean={mean:.4f} wilson=[{low:.4f}, {high:.4f}]"


def _write_text(path: Path, text: str) -> None:
    """Write one text artifact.

    Parameters
    ----------
    path : pathlib.Path
        Destination path.
    text : str
        File content.

    Returns
    -------
    None
        The file is written.
    """
    path.write_text(text, encoding="utf-8")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write one JSON artifact.

    Parameters
    ----------
    path : pathlib.Path
        Destination path.
    payload : dict[str, Any]
        JSON payload.

    Returns
    -------
    None
        The file is written.
    """
    _write_text(path, json.dumps(payload, indent=2, default=str) + "\n")


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    """Write one JSONL artifact.

    Parameters
    ----------
    path : pathlib.Path
        Destination path.
    records : list[dict[str, Any]]
        Run records.

    Returns
    -------
    None
        The file is written.
    """
    lines = [json.dumps(record, default=str) for record in records]
    _write_text(path, "\n".join(lines) + "\n")
