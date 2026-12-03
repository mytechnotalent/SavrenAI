"""Offline tests for the BFCL split loader, adapter, and campaign CLI."""

from __future__ import annotations

import importlib.util
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from meta_harness.evalbench import bfcl
from meta_harness.evalbench.kernel import ARTIFACTS
from meta_harness.evalbench.kernel import GradeResult
from meta_harness.evalbench.kernel import TaskOutcome
from scripts.bfcl_campaign import _checker
from scripts.bfcl_campaign import main as campaign_main

HAS_BFCL = importlib.util.find_spec("bfcl_eval") is not None

_PROMPT = {
    "id": "simple_python_0",
    "question": [[{"role": "user", "content": "Find the area."}]],
    "function": [
        {
            "name": "calculate_triangle_area",
            "description": "Calculate area.",
            "parameters": {
                "type": "dict",
                "properties": {"base": {"type": "integer"}},
                "required": ["base"],
            },
        }
    ],
}
_ANSWER = {
    "id": "simple_python_0",
    "ground_truth": [{"calculate_triangle_area": {"base": [10]}}],
}


class _Client:
    """Deterministic client that calls the first tool once."""

    def __init__(self) -> None:
        """Zero the usage counters.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The client is ready.
        """
        self.model = "fake-model"
        self.provider = "fake"
        self.call_count = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.cost = 0.0
        self.model_seconds = 0.0

    def chat(self, messages, tools):
        """Call the first tool once, then answer with text.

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
        if any(message.get("role") == "tool" for message in messages):
            return _text("done")
        return _call(tools)

    def complete(self, system, user, temperature=0.2):
        """Return an empty completion.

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
            Empty text.
        """
        self.call_count += 1
        return ""


def _text(answer: str) -> dict:
    """Build a plain assistant response.

    Parameters
    ----------
    answer : str
        Answer text.

    Returns
    -------
    dict
        Chat response body.
    """
    message = {"role": "assistant", "content": answer}
    return {"choices": [{"message": message}]}


def _call(tools) -> dict:
    """Build a tool-call response for the first advertised tool.

    Parameters
    ----------
    tools : list[dict]
        Tool schemas.

    Returns
    -------
    dict
        Chat response body.
    """
    name = tools[0]["function"]["name"]
    function = {"name": name, "arguments": json.dumps({"base": 10})}
    call = {"id": "call-1", "type": "function", "function": function}
    message = {"role": "assistant", "content": "", "tool_calls": [call]}
    return {"choices": [{"message": message}]}


def _write(path: Path, records) -> None:
    """Write records as JSONL regardless of suffix.

    Parameters
    ----------
    path : pathlib.Path
        Destination file.
    records : list
        Records to encode.

    Returns
    -------
    None
        The file is written.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(record) for record in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _root(directory: str, category: str = "simple_python") -> Path:
    """Build a minimal BFCL data root.

    Parameters
    ----------
    directory : str
        Temporary directory.
    category : str
        Category to populate.

    Returns
    -------
    pathlib.Path
        Data root.
    """
    root = Path(directory) / "data"
    _write(root / f"BFCL_v4_{category}.json", [_PROMPT])
    if category not in bfcl.RELEVANCE_CATEGORIES:
        path = root / "possible_answer" / f"BFCL_v4_{category}.json"
        _write(path, [_ANSWER])
    return root


class CategoryTests(unittest.TestCase):
    """Verify category expansion."""

    def test_collection_expands(self) -> None:
        """A named collection expands to every category.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The single-turn collection is complete.
        """
        names = bfcl.resolve_categories("single_turn")
        self.assertEqual(names, bfcl.SINGLE_TURN_CATEGORIES)

    def test_comma_list_dedupes(self) -> None:
        """A comma list keeps order and drops duplicates.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The repeated category appears once.
        """
        names = bfcl.resolve_categories("simple_python,live,simple_python")
        self.assertEqual(names[0], "simple_python")
        self.assertEqual(names.count("simple_python"), 1)

    def test_unknown_category_raises(self) -> None:
        """An unknown category is rejected.

        Parameters
        ----------
        None

        Returns
        -------
        None
            A ValueError names the token.
        """
        with self.assertRaises(ValueError):
            bfcl.resolve_categories("not_a_split")

    def test_python_collection_excludes_other_languages(self) -> None:
        """The Python collection omits Java and JavaScript splits.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Only Python-call categories are returned.
        """
        names = bfcl.resolve_categories("python")
        self.assertNotIn("simple_java", names)
        self.assertNotIn("simple_javascript", names)
        self.assertIn("live_multiple", names)

    def test_collections_are_disjoint(self) -> None:
        """Live and non-live collections cover every single-turn category.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The union matches the full category list.
        """
        live = set(bfcl.resolve_categories("live"))
        non_live = set(bfcl.resolve_categories("non_live"))
        self.assertEqual(live | non_live, set(bfcl.SINGLE_TURN_CATEGORIES))
        self.assertFalse(live & non_live)


class LoadTests(unittest.TestCase):
    """Verify split loading from a synthetic data root."""

    def test_load_builds_task(self) -> None:
        """A split entry becomes a task with ground truth.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Case, prompt, and answer are aligned.
        """
        with tempfile.TemporaryDirectory() as directory:
            tasks = bfcl.load_split("simple_python", _root(directory))
        observed = _task_view(tasks[0])
        expected = ("simple_python_0", "Find the area.", False, "python")
        self.assertEqual(observed, expected)
        check = tasks[0].possible_answer[0]["calculate_triangle_area"]
        self.assertEqual(check, {"base": [10]})

    def test_load_relevance_has_no_answers(self) -> None:
        """A relevance split loads without ground truth.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The task is marked as relevance-only.
        """
        with tempfile.TemporaryDirectory() as directory:
            root = _root(directory, "irrelevance")
            tasks = bfcl.load_split("irrelevance", root)
        self.assertTrue(tasks[0].relevance)
        self.assertIsNone(tasks[0].possible_answer)

    def test_load_limit(self) -> None:
        """A positive limit keeps the leading tasks.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Only one task is returned.
        """
        with tempfile.TemporaryDirectory() as directory:
            tasks = bfcl.load_split("simple_python", _root(directory), 1)
        self.assertEqual(len(tasks), 1)

    def test_data_root_override(self) -> None:
        """An explicit data root is used as given.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The path is returned unchanged.
        """
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(bfcl.data_root(root), root)

    @unittest.skipIf(HAS_BFCL, "bfcl-eval is installed")
    def test_missing_checker_reports_install_hint(self) -> None:
        """A missing official checker raises an actionable error.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The optional extra is named in the error.
        """
        with self.assertRaisesRegex(RuntimeError, "savrenai\\[bfcl\\]"):
            bfcl.ensure_checker()


class SerializeTests(unittest.TestCase):
    """Verify call serialization for the official decoder."""

    def test_serialize_calls(self) -> None:
        """Normalized calls render as Python call text.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Arguments keep their Python literal form.
        """
        calls = [{"name": "f", "arguments": {"a": 1, "b": "x"}}]
        self.assertEqual(bfcl.serialize_calls(calls), "f(a=1, b='x')")

    def test_serialize_empty(self) -> None:
        """No calls render as an empty string.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The empty list is empty text.
        """
        self.assertEqual(bfcl.serialize_calls([]), "")

    def test_python_booleans_stay_python(self) -> None:
        """Python literals keep their capitalised keywords.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Booleans and None use Python spelling.
        """
        calls = [{"name": "f", "arguments": {"a": True, "b": None}}]
        self.assertEqual(bfcl.serialize_calls(calls), "f(a=True, b=None)")

    def test_javascript_uses_lowercase_keywords(self) -> None:
        """JavaScript calls use lowercase booleans and object literals.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Nested objects render as JavaScript source.
        """
        calls = [{"name": "f", "arguments": {"a": True, "b": {"c": 1}}}]
        text = bfcl.serialize_calls(calls, "javascript")
        self.assertEqual(text, 'f(a=true, b={"c": 1})')

    def test_java_uses_lowercase_keywords(self) -> None:
        """Java calls use lowercase booleans and a HashMap source form.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Nested objects render as HashMap initialisers.
        """
        calls = [{"name": "f", "arguments": {"a": False, "b": {"c": 1}}}]
        text = bfcl.serialize_calls(calls, "java")
        self.assertEqual(text, 'f(a=false, b=new HashMap<>(){{put("c", 1);}})')

    def test_java_array_uses_declared_type(self) -> None:
        """A declared Array parameter renders a typed Java array.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The item type drives the array source type.
        """
        functions = _array_functions()
        calls = [{"name": "f", "arguments": {"a": [1, 2]}}]
        text = bfcl.serialize_calls(calls, "java", functions)
        self.assertEqual(text, "f(a=new int[]{1, 2})")

    def test_java_long_and_float_suffixes(self) -> None:
        """Java numeric literals carry the suffix the checker requires.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Long and float parameters are suffixed.
        """
        functions = _numeric_functions()
        calls = [{"name": "f", "arguments": {"a": 5, "b": 1.5}}]
        text = bfcl.serialize_calls(calls, "java", functions)
        self.assertEqual(text, "f(a=5L, b=1.5f)")

    def test_java_char_literal(self) -> None:
        """A Java char parameter renders a character literal.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The single character is single quoted.
        """
        functions = _char_functions()
        calls = [{"name": "f", "arguments": {"a": "x"}}]
        text = bfcl.serialize_calls(calls, "java", functions)
        self.assertEqual(text, "f(a='x')")


def _array_functions() -> list[dict]:
    """Return one Java function with an integer array parameter.

    Parameters
    ----------
    None

    Returns
    -------
    list[dict]
        BFCL function definition.
    """
    schema = {"type": "Array", "items": {"type": "integer"}}
    params = {"properties": {"a": schema}}
    return [{"name": "f", "parameters": params}]


def _numeric_functions() -> list[dict]:
    """Return one Java function with long and float parameters.

    Parameters
    ----------
    None

    Returns
    -------
    list[dict]
        BFCL function definition.
    """
    params = {"properties": {"a": {"type": "long"}, "b": {"type": "float"}}}
    return [{"name": "f", "parameters": params}]


def _char_functions() -> list[dict]:
    """Return one Java function with a char parameter.

    Parameters
    ----------
    None

    Returns
    -------
    list[dict]
        BFCL function definition.
    """
    params = {"properties": {"a": {"type": "char"}}}
    return [{"name": "f", "parameters": params}]


class AdapterTests(unittest.TestCase):
    """Verify the adapter and local grade path."""

    def test_adapter_uses_injected_checker(self) -> None:
        """The adapter delegates grading to its checker.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The injected result is returned.
        """
        with tempfile.TemporaryDirectory() as directory:
            result, prompt = _adapter_probe(directory)
        self.assertTrue(result.passed)
        self.assertEqual(result.output, "ok")
        self.assertEqual(prompt, "Find the area.")

    def test_local_grade_matches_calls(self) -> None:
        """The local scorer passes the expected call and fails a wrong one.

        Parameters
        ----------
        None

        Returns
        -------
        None
            Correct arguments pass and wrong arguments fail.
        """
        with tempfile.TemporaryDirectory() as directory:
            task = _task(directory)
        good = TaskOutcome(tool_calls=[_expected_call()])
        bad = TaskOutcome(tool_calls=[_expected_call(value=1)])
        self.assertTrue(bfcl.local_grade(task, good).passed)
        self.assertFalse(bfcl.local_grade(task, bad).passed)

    def test_local_grade_reports_errors(self) -> None:
        """A runner error is a failed grade.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The error text is preserved.
        """
        with tempfile.TemporaryDirectory() as directory:
            task = _task(directory)
        result = bfcl.local_grade(task, TaskOutcome(error="boom"))
        self.assertFalse(result.passed)
        self.assertEqual(result.output, "boom")


@unittest.skipUnless(HAS_BFCL, "bfcl-eval is not installed")
class OfficialTests(unittest.TestCase):
    """Verify the official checker against a synthetic entry."""

    def test_official_grade_passes_expected_call(self) -> None:
        """The official checker accepts the ground-truth call.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The expected call is valid.
        """
        with tempfile.TemporaryDirectory() as directory:
            task = _task(directory)
        outcome = TaskOutcome(tool_calls=[_expected_call()])
        self.assertTrue(bfcl.official_grade(task, outcome).passed)

    def test_official_grade_fails_wrong_value(self) -> None:
        """The official checker rejects a wrong argument value.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The wrong call is invalid and reports detail.
        """
        with tempfile.TemporaryDirectory() as directory:
            task = _task(directory)
        outcome = TaskOutcome(tool_calls=[_expected_call(value=1)])
        result = bfcl.official_grade(task, outcome)
        self.assertFalse(result.passed)
        self.assertTrue(result.output)

    def test_checker_import_restores_getaddrinfo(self) -> None:
        """Loading the official checker undoes third-party socket patches.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The process resolver is unchanged after the import.
        """
        original = socket.getaddrinfo
        bfcl._checker_tools()
        self.assertIs(socket.getaddrinfo, original)


class CliTests(unittest.TestCase):
    """Verify the BFCL CLI writes citable artifacts."""

    def test_cli_local_campaign(self) -> None:
        """A short local campaign writes every artifact and passes.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The exit status is zero and the gate is satisfied.
        """
        with tempfile.TemporaryDirectory() as directory:
            status, names, summary = _cli_probe(directory)
        self.assertEqual(status, 0)
        self.assertEqual(names, set(ARTIFACTS))
        self.assertTrue(summary["citable"])

    def test_official_mode_preflights_checker(self) -> None:
        """Official grading fails before a campaign when the checker is gone.

        Parameters
        ----------
        None

        Returns
        -------
        None
            The dependency error is raised by checker selection.
        """
        with patch.object(
            bfcl, "ensure_checker", side_effect=RuntimeError("missing")
        ):
            with self.assertRaises(RuntimeError):
                _checker("official")


def _task_view(task):
    """Return the identifying fields of a loaded task.

    Parameters
    ----------
    task : BFCLTask
        Loaded task.

    Returns
    -------
    tuple
        Id, prompt, relevance flag, and language.
    """
    return (task.id, task.case.prompt, task.relevance, task.language)


def _pass_checker(task, outcome):
    """Return a passing grade for adapter tests.

    Parameters
    ----------
    task : BFCLTask
        Task being graded.
    outcome : TaskOutcome
        Runner outcome.

    Returns
    -------
    GradeResult
        Passing grade with ``ok`` detail.
    """
    return GradeResult(True, "ok")


def _adapter_probe(directory: str):
    """Exercise one adapter cycle and return its result.

    Parameters
    ----------
    directory : str
        Temporary directory.

    Returns
    -------
    tuple
        Grade result and rendered prompt.
    """
    task = _task(directory)
    adapter = bfcl.BFCLAdapter(("simple_python",), _pass_checker)
    root = adapter.prepare(task, Path(directory) / "work")
    result = adapter.grade(root, task, TaskOutcome())
    prompt = adapter.render_prompt(task)
    adapter.cleanup(root)
    return result, prompt


def _cli_probe(directory: str):
    """Run one short local CLI campaign and read its artifacts.

    Parameters
    ----------
    directory : str
        Temporary directory.

    Returns
    -------
    tuple
        Exit status, artifact names, and parsed summary.
    """
    out = Path(directory) / "out"
    argv = _argv(_root(directory), out)
    status = campaign_main(argv, client=_Client())
    names = {path.name for path in out.iterdir()}
    summary = json.loads((out / "summary.json").read_text())
    return status, names, summary


def _argv(root: Path, out: Path) -> list[str]:
    """Build a short local five-repeat CLI command.

    Parameters
    ----------
    root : pathlib.Path
        BFCL data root.
    out : pathlib.Path
        Artifact directory.

    Returns
    -------
    list[str]
        Command line arguments.
    """
    return _argv_split(root) + _argv_run(out)


def _argv_split(root: Path) -> list[str]:
    """Build the split and data-root arguments.

    Parameters
    ----------
    root : pathlib.Path
        BFCL data root.

    Returns
    -------
    list[str]
        Split arguments.
    """
    return [
        "--categories",
        "simple_python",
        "--limit",
        "1",
        "--data-root",
        str(root),
    ]


def _argv_run(out: Path) -> list[str]:
    """Build the repeat, grade, and gate arguments.

    Parameters
    ----------
    out : pathlib.Path
        Artifact directory.

    Returns
    -------
    list[str]
        Run arguments.
    """
    claim = "local scorer agrees with the official shape"
    args = ["--repeats", "5", "--grade", "local", "--out", str(out)]
    return args + ["--hypothesis", claim, "--require-gate"]


def _expected_call(value: int = 10) -> dict:
    """Build the normalized ground-truth call.

    Parameters
    ----------
    value : int
        Base value.

    Returns
    -------
    dict
        Normalized call.
    """
    return {"name": "calculate_triangle_area", "arguments": {"base": value}}


def _task(directory: str):
    """Load the synthetic task used by adapter tests.

    Parameters
    ----------
    directory : str
        Temporary directory.

    Returns
    -------
    BFCLTask
        First task from the synthetic split.
    """
    return bfcl.load_split("simple_python", _root(directory))[0]
