"""Load BFCL v4 single-turn splits and score them officially."""

from __future__ import annotations

import importlib
import json
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from meta_harness.evalbench.adapters import bfcl_cases
from meta_harness.evalbench.cases import Case
from meta_harness.evalbench.cases import score_case
from meta_harness.evalbench.kernel import GradeResult
from meta_harness.evalbench.kernel import TaskOutcome

MODEL_NAME = "gorilla-openfunctions-v2"
RELEVANCE_CATEGORIES = (
    "irrelevance",
    "live_irrelevance",
    "live_relevance",
)
SINGLE_TURN_CATEGORIES = (
    "simple_python",
    "simple_java",
    "simple_javascript",
    "multiple",
    "parallel",
    "parallel_multiple",
    "irrelevance",
    "live_simple",
    "live_multiple",
    "live_parallel",
    "live_parallel_multiple",
    "live_irrelevance",
    "live_relevance",
)
COLLECTIONS = {
    "single_turn": SINGLE_TURN_CATEGORIES,
    "python": (
        "simple_python",
        "multiple",
        "parallel",
        "parallel_multiple",
        "irrelevance",
        "live_simple",
        "live_multiple",
        "live_parallel",
        "live_parallel_multiple",
        "live_irrelevance",
        "live_relevance",
    ),
    "live": tuple(name for name in SINGLE_TURN_CATEGORIES if "live" in name),
    "non_live": tuple(
        name for name in SINGLE_TURN_CATEGORIES if "live" not in name
    ),
}
LANGUAGES = {"simple_java": "java", "simple_javascript": "javascript"}
_HANDLER: Any = None
_ORIGINAL_GETADDRINFO = socket.getaddrinfo


@dataclass
class BFCLTask:
    """One BFCL entry with its case, prompt, and ground truth."""

    id: str
    category: str
    case: Case
    prompt_entry: dict[str, Any]
    possible_answer: Any
    relevance: bool
    language: str
    return_format: str


class BFCLAdapter:
    """Adapter over BFCL single-turn tasks with an official checker."""

    name = "bfcl"
    version = "v4"

    def __init__(self, categories, checker=None) -> None:
        """Store the split names and the per-task checker.

        Parameters
        ----------
        categories : sequence of str
            BFCL categories in run order.
        checker : callable or None
            Task checker, defaulting to the official checker.

        Returns
        -------
        None
            The adapter is ready.
        """
        self.categories = tuple(categories)
        self.checker = checker or official_grade

    def prepare(self, task: BFCLTask, workspace: Path) -> Path:
        """Return the scratch directory for one task.

        Parameters
        ----------
        task : BFCLTask
            Task being run.
        workspace : pathlib.Path
            Empty scratch directory.

        Returns
        -------
        pathlib.Path
            The same scratch directory.
        """
        return Path(workspace)

    def render_prompt(self, task: BFCLTask) -> str:
        """Return the visible user prompt.

        Parameters
        ----------
        task : BFCLTask
            Task being run.

        Returns
        -------
        str
            Joined user turns.
        """
        return task.case.prompt

    def grade(
        self, workspace: Path, task: BFCLTask, outcome: TaskOutcome
    ) -> GradeResult:
        """Score one task with the configured checker.

        Parameters
        ----------
        workspace : pathlib.Path
            Scratch directory, unused.
        task : BFCLTask
            Task being graded.
        outcome : TaskOutcome
            Runner output with normalized tool calls.

        Returns
        -------
        GradeResult
            Whether the calls pass and checker detail.
        """
        return self.checker(task, outcome)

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

    @property
    def config(self) -> dict[str, Any]:
        """Return the pinned split and checker configuration.

        Parameters
        ----------
        None

        Returns
        -------
        dict[str, Any]
            Categories and checker name.
        """
        return {
            "categories": list(self.categories),
            "checker": getattr(self.checker, "__name__", "custom"),
        }


def resolve_categories(spec: str) -> tuple[str, ...]:
    """Expand a comma list or a named BFCL collection.

    Parameters
    ----------
    spec : str
        Collection name or comma-separated category list.

    Returns
    -------
    tuple[str, ...]
        Ordered, de-duplicated categories.

    Raises
    ------
    ValueError
        When a token names no known category.
    """
    tokens = [token.strip() for token in spec.split(",") if token.strip()]
    resolved: list[str] = []
    for token in tokens:
        resolved.extend(_expand(token))
    return tuple(dict.fromkeys(resolved))


def _expand(token: str) -> list[str]:
    """Expand one collection or category token.

    Parameters
    ----------
    token : str
        Collection or category name.

    Returns
    -------
    list[str]
        Categories named by the token.

    Raises
    ------
    ValueError
        When the token is unknown.
    """
    if token in COLLECTIONS:
        return list(COLLECTIONS[token])
    if token in SINGLE_TURN_CATEGORIES:
        return [token]
    raise ValueError(f"unknown BFCL category: {token}")


def data_root(explicit: Path | str | None = None) -> Path:
    """Locate the bundled BFCL data directory.

    Parameters
    ----------
    explicit : pathlib.Path or str or None
        Optional override pointing at a BFCL data directory.

    Returns
    -------
    pathlib.Path
        Directory holding the BFCL_v4 files.

    Raises
    ------
    RuntimeError
        When bfcl-eval is not installed and no override is given.
    """
    if explicit:
        return Path(explicit)
    ensure_checker()
    return Path(importlib.import_module("bfcl_eval").__file__).parent / "data"


def ensure_checker() -> None:
    """Raise when the official BFCL checker is unavailable.

    Parameters
    ----------
    None

    Returns
    -------
    None
        The checker package is importable.

    Raises
    ------
    RuntimeError
        When the optional checker dependency is missing.
    """
    try:
        importlib.import_module("bfcl_eval")
    except ImportError as exc:
        raise RuntimeError("pip install 'savrenai[bfcl]'") from exc


def load_split(
    category: str, root: Path | str | None = None, limit: int = 0
) -> list[BFCLTask]:
    """Load one BFCL category as kernel tasks.

    Parameters
    ----------
    category : str
        BFCL category name.
    root : pathlib.Path or str or None
        Optional data directory override.
    limit : int
        Maximum tasks to keep, or zero for all.

    Returns
    -------
    list[BFCLTask]
        Tasks in file order.
    """
    base = data_root(root)
    prompts = _jsonl(base / f"BFCL_v4_{category}.json")
    answers = _answers(category, base)
    cases = bfcl_cases(prompts, answers)
    tasks = _tasks(cases, prompts, answers, category)
    return tasks[:limit] if limit > 0 else tasks


def load_tasks(
    categories, root: Path | str | None = None, limit: int = 0
) -> list[BFCLTask]:
    """Load several BFCL categories in order.

    Parameters
    ----------
    categories : sequence of str
        BFCL category names.
    root : pathlib.Path or str or None
        Optional data directory override.
    limit : int
        Per-category task limit, or zero for all.

    Returns
    -------
    list[BFCLTask]
        Concatenated tasks.
    """
    tasks: list[BFCLTask] = []
    for category in categories:
        tasks.extend(load_split(category, root, limit))
    return tasks


def _answers(category: str, base: Path) -> list[dict[str, Any]]:
    """Load ground truth for a category that has any.

    Parameters
    ----------
    category : str
        BFCL category name.
    base : pathlib.Path
        BFCL data directory.

    Returns
    -------
    list[dict[str, Any]]
        Ground-truth entries, or an empty list for relevance splits.
    """
    if category in RELEVANCE_CATEGORIES:
        return []
    path = base / "possible_answer" / f"BFCL_v4_{category}.json"
    return _jsonl(path)


def _jsonl(path: Path) -> list[dict[str, Any]]:
    """Parse a JSONL file with a .json suffix.

    Parameters
    ----------
    path : pathlib.Path
        Source file.

    Returns
    -------
    list[dict[str, Any]]
        Parsed non-empty lines.
    """
    text = path.read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if line.strip()]
    return [json.loads(line) for line in lines]


def _tasks(
    cases: list[Case],
    prompts: list[dict[str, Any]],
    answers: list[dict[str, Any]],
    category: str,
) -> list[BFCLTask]:
    """Pair cases with their prompt and ground-truth entries.

    Parameters
    ----------
    cases : list[Case]
        Converted cases.
    prompts : list[dict[str, Any]]
        BFCL prompt entries.
    answers : list[dict[str, Any]]
        BFCL ground-truth entries, or an empty list.
    category : str
        BFCL category name.

    Returns
    -------
    list[BFCLTask]
        Tasks aligned by position.
    """
    tasks: list[BFCLTask] = []
    for index, case in enumerate(cases):
        answer = answers[index] if answers else None
        tasks.append(_task(case, prompts[index], answer, category))
    return tasks


def _task(
    case: Case,
    prompt_entry: dict[str, Any],
    answer: dict[str, Any] | None,
    category: str,
) -> BFCLTask:
    """Build one task from its aligned records.

    Parameters
    ----------
    case : Case
        Converted case.
    prompt_entry : dict[str, Any]
        BFCL prompt entry.
    answer : dict[str, Any] or None
        BFCL ground-truth entry, absent for relevance splits.
    category : str
        BFCL category name.

    Returns
    -------
    BFCLTask
        Task with language and relevance metadata.
    """
    language = LANGUAGES.get(category, "python")
    possible = answer["ground_truth"] if answer else None
    payload = {"id": case.id, "category": category, "case": case}
    payload.update(_task_context(prompt_entry, possible, category, language))
    return BFCLTask(**payload)


def _task_context(
    prompt_entry: dict[str, Any],
    possible: Any,
    category: str,
    language: str,
) -> dict[str, Any]:
    """Collect the metadata fields of a task.

    Parameters
    ----------
    prompt_entry : dict[str, Any]
        BFCL prompt entry.
    possible : Any
        Ground-truth calls, or ``None`` for relevance splits.
    category : str
        BFCL category name.
    language : str
        Call language.

    Returns
    -------
    dict[str, Any]
        Metadata fields for the task constructor.
    """
    return {
        "prompt_entry": prompt_entry,
        "possible_answer": possible,
        "relevance": category in RELEVANCE_CATEGORIES,
        "language": language,
        "return_format": language,
    }


def serialize_calls(
    calls: list[dict[str, Any]],
    language: str = "python",
    functions: list[dict[str, Any]] | None = None,
) -> str:
    """Render normalized calls as BFCL call text for one language.

    Parameters
    ----------
    calls : list[dict[str, Any]]
        Normalized calls with name and arguments.
    language : str
        ``python``, ``java``, or ``javascript``.
    functions : list[dict[str, Any]] or None
        BFCL function definitions used to look up parameter types.

    Returns
    -------
    str
        Comma-separated call text.
    """
    schemas = _param_schemas(functions)
    parts = [_call_text(call, language, schemas) for call in calls]
    return ", ".join(parts)


def _param_schemas(
    functions: list[dict[str, Any]] | None,
) -> dict[str, dict[str, Any]]:
    """Index parameter schemas by function name.

    Parameters
    ----------
    functions : list[dict[str, Any]] or None
        BFCL function definitions.

    Returns
    -------
    dict[str, dict[str, Any]]
        Function name to parameter schema mapping.
    """
    schemas = {}
    for function in functions or []:
        params = (function.get("parameters") or {}).get("properties") or {}
        schemas[str(function.get("name", ""))] = params
    return schemas


def _call_text(
    call: dict[str, Any],
    language: str,
    schemas: dict[str, dict[str, Any]],
) -> str:
    """Render one normalized call in the requested language.

    Parameters
    ----------
    call : dict[str, Any]
        Normalized call.
    language : str
        Target call language.
    schemas : dict[str, dict[str, Any]]
        Function name to parameter schema mapping.

    Returns
    -------
    str
        One rendered call.
    """
    name = str(call.get("name", ""))
    params = schemas.get(name, {})
    arguments = call.get("arguments") or {}
    rendered = ", ".join(
        f"{key}={_value_text(value, language, params.get(key))}"
        for key, value in arguments.items()
    )
    return f"{name}({rendered})"


def _value_text(value: Any, language: str, schema: Any) -> str:
    """Render one argument value for the target language.

    Parameters
    ----------
    value : Any
        Argument value.
    language : str
        Target call language.
    schema : Any
        Declared parameter schema, when known.

    Returns
    -------
    str
        Rendered argument literal.
    """
    if language == "java":
        return _java_value(value, schema)
    if language == "javascript":
        return _js_value(value)
    return repr(value)


def _js_value(value: Any) -> str:
    """Render one JavaScript literal.

    Parameters
    ----------
    value : Any
        Argument value.

    Returns
    -------
    str
        JavaScript source literal.
    """
    if isinstance(value, dict):
        return _js_object(value)
    if isinstance(value, (list, tuple)):
        return _js_array(value)
    return _js_scalar(value)


def _js_scalar(value: Any) -> str:
    """Render a JavaScript scalar literal.

    Parameters
    ----------
    value : Any
        Scalar argument value.

    Returns
    -------
    str
        JavaScript source literal.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, str):
        return json.dumps(value)
    return repr(value)


def _js_object(value: dict[str, Any]) -> str:
    """Render a JavaScript object literal.

    Parameters
    ----------
    value : dict[str, Any]
        Object entries.

    Returns
    -------
    str
        JavaScript object source.
    """
    pairs = [
        f"{json.dumps(str(key))}: {_js_value(item)}"
        for key, item in value.items()
    ]
    return "{" + ", ".join(pairs) + "}"


def _js_array(value: Any) -> str:
    """Render a JavaScript array literal.

    Parameters
    ----------
    value : Any
        Sequence of values.

    Returns
    -------
    str
        JavaScript array source.
    """
    return "[" + ", ".join(_js_value(item) for item in value) + "]"


def _java_value(value: Any, schema: Any) -> str:
    """Render one Java literal.

    Parameters
    ----------
    value : Any
        Argument value.
    schema : Any
        Declared parameter schema, when known.

    Returns
    -------
    str
        Java source literal.
    """
    if isinstance(value, dict):
        return _java_map(value)
    if isinstance(value, (list, tuple)):
        return _java_list(value, schema)
    return _java_scalar(value, schema)


def _java_scalar(value: Any, schema: Any) -> str:
    """Render a Java scalar literal.

    Parameters
    ----------
    value : Any
        Scalar argument value.
    schema : Any
        Declared parameter schema, when known.

    Returns
    -------
    str
        Java source literal.
    """
    declared = (schema or {}).get("type")
    if isinstance(value, bool) or value is None:
        return _java_keyword(value)
    if isinstance(value, str):
        return _java_string(value, declared)
    return _java_number(value, declared)


def _java_keyword(value: Any) -> str:
    """Render a Java boolean or null literal.

    Parameters
    ----------
    value : Any
        Boolean or ``None``.

    Returns
    -------
    str
        Java keyword.
    """
    if value is None:
        return "null"
    return "true" if value else "false"


def _java_string(value: str, declared: Any) -> str:
    """Render a Java string or character literal.

    Parameters
    ----------
    value : str
        String value.
    declared : Any
        Declared parameter type.

    Returns
    -------
    str
        Java source literal.
    """
    if declared == "char" and len(value) == 1:
        return "'" + value + "'"
    return json.dumps(value)


def _java_number(value: Any, declared: Any) -> str:
    """Render a Java numeric literal with its required suffix.

    Parameters
    ----------
    value : Any
        Numeric value.
    declared : Any
        Declared parameter type.

    Returns
    -------
    str
        Java source literal.
    """
    if declared == "long" and isinstance(value, int):
        return f"{value}L"
    if declared == "float":
        return f"{value}f"
    return repr(value)


def _java_map(value: dict[str, Any]) -> str:
    """Render a Java hash map initializer.

    Parameters
    ----------
    value : dict[str, Any]
        Map entries.

    Returns
    -------
    str
        Anonymous HashMap initializer.
    """
    pairs = [
        f"put({json.dumps(str(key))}, {_java_value(item, None)})"
        for key, item in value.items()
    ]
    return "new HashMap<>(){{" + ";".join(pairs) + ";}}"


def _java_list(value: Any, schema: Any) -> str:
    """Render a Java array or list literal.

    Parameters
    ----------
    value : Any
        Sequence of values.
    schema : Any
        Declared parameter schema, when known.

    Returns
    -------
    str
        Java array or ArrayList literal.
    """
    items = ", ".join(_java_value(item, _items(schema)) for item in value)
    if (schema or {}).get("type") == "Array":
        type_name = _java_type((_items(schema) or {}).get("type", "Object"))
        return f"new {type_name}[]{{{items}}}"
    return f"new ArrayList<>(Arrays.asList({items}))"


def _items(schema: Any) -> Any:
    """Return the item schema of a collection parameter.

    Parameters
    ----------
    schema : Any
        Declared parameter schema, when known.

    Returns
    -------
    Any
        Item schema, or None.
    """
    return (schema or {}).get("items")


_JAVA_TYPES = {
    "integer": "int",
    "long": "long",
    "short": "short",
    "byte": "byte",
    "float": "float",
    "double": "double",
    "boolean": "boolean",
    "char": "char",
    "String": "String",
    "any": "Object",
    "HashMap": "HashMap",
}


def _java_type(declared: str) -> str:
    """Map a BFCL Java type name to a Java source type.

    Parameters
    ----------
    declared : str
        BFCL declared type.

    Returns
    -------
    str
        Java source type name.
    """
    return _JAVA_TYPES.get(str(declared), str(declared))


def local_grade(task: BFCLTask, outcome: TaskOutcome) -> GradeResult:
    """Score one task with the local deterministic tool scorer.

    Parameters
    ----------
    task : BFCLTask
        Task being graded.
    outcome : TaskOutcome
        Runner output.

    Returns
    -------
    GradeResult
        Whether the local scorer passed.
    """
    if outcome.error:
        return GradeResult(False, outcome.error)
    passed = score_case(task.case, outcome.answer, outcome.tool_calls)
    return GradeResult(bool(passed), f"local:{task.id}")


def official_grade(task: BFCLTask, outcome: TaskOutcome) -> GradeResult:
    """Score one task with the official bfcl-eval checker.

    Parameters
    ----------
    task : BFCLTask
        Task being graded.
    outcome : TaskOutcome
        Runner output with normalized calls.

    Returns
    -------
    GradeResult
        Whether the official checker passed and its detail.
    """
    if outcome.error:
        return GradeResult(False, outcome.error)
    try:
        return _check(task, outcome)
    except Exception as exc:
        return GradeResult(False, str(exc)[:400])


def _check(task: BFCLTask, outcome: TaskOutcome) -> GradeResult:
    """Dispatch one task to the official AST or relevance checker.

    Parameters
    ----------
    task : BFCLTask
        Task being graded.
    outcome : TaskOutcome
        Runner output.

    Returns
    -------
    GradeResult
        Official checker result.
    """
    text = _serialized(task, outcome)
    handler = _handler()
    if task.relevance:
        return _relevance_grade(handler, task, text)
    return _ast_grade(handler, task, text)


def _serialized(task: BFCLTask, outcome: TaskOutcome) -> str:
    """Render a task outcome in its BFCL call language.

    Parameters
    ----------
    task : BFCLTask
        Task being graded.
    outcome : TaskOutcome
        Runner output.

    Returns
    -------
    str
        Call text for the official decoder.
    """
    functions = task.prompt_entry.get("function")
    return serialize_calls(outcome.tool_calls, task.language, functions)


def _ast_grade(handler: Any, task: BFCLTask, text: str) -> GradeResult:
    """Grade one AST task with the official entry checker.

    Parameters
    ----------
    handler : Any
        Gorilla decode handler.
    task : BFCLTask
        Task being graded.
    text : str
        Serialized model calls.

    Returns
    -------
    GradeResult
        Official checker result.
    """
    language, return_format, runner = _checker_tools()
    args = (handler, task.id, text, task.possible_answer)
    args += (task.prompt_entry, MODEL_NAME, task.category)
    args += (language(task.language), return_format(task.return_format), False)
    return _result(runner._evaluate_single_ast_entry(*args))


def _relevance_grade(handler: Any, task: BFCLTask, text: str) -> GradeResult:
    """Grade one relevance task with the official entry checker.

    Parameters
    ----------
    handler : Any
        Gorilla decode handler.
    task : BFCLTask
        Task being graded.
    text : str
        Serialized model calls.

    Returns
    -------
    GradeResult
        Official checker result.
    """
    runner = _checker_tools()[2]
    args = (handler, task.id, text, task.prompt_entry)
    args += (MODEL_NAME, task.category)
    return _result(runner._evaluate_single_relevance_entry(*args))


def _checker_tools() -> tuple[Any, Any, Any]:
    """Import the official enums and entry checkers lazily.

    Parameters
    ----------
    None

    Returns
    -------
    tuple[Any, Any, Any]
        Language enum, return-format enum, and runner module.
    """
    enums = importlib.import_module("bfcl_eval.constants.enums")
    runner = importlib.import_module("bfcl_eval.eval_checker.eval_runner")
    _restore_getaddrinfo(_ORIGINAL_GETADDRINFO)
    return enums.Language, enums.ReturnFormat, runner


def _restore_getaddrinfo(original: Any) -> None:
    """Undo a third-party socket resolver monkeypatch.

    Parameters
    ----------
    original : Any
        Resolver captured before importing the official checker.

    Returns
    -------
    None
        The process resolver is restored when it changed.
    """
    if socket.getaddrinfo is not original:
        socket.getaddrinfo = original


def _handler() -> Any:
    """Return the cached Gorilla decode handler.

    Parameters
    ----------
    None

    Returns
    -------
    Any
        Cached handler instance.
    """
    global _HANDLER
    if _HANDLER is None:
        module = importlib.import_module(
            "bfcl_eval.model_handler.api_inference.gorilla"
        )
        _HANDLER = module.GorillaHandler(MODEL_NAME, 0, "savrenai", False)
    return _HANDLER


def _result(payload: dict[str, Any]) -> GradeResult:
    """Convert an official checker payload into a grade result.

    Parameters
    ----------
    payload : dict[str, Any]
        Official checker entry result.

    Returns
    -------
    GradeResult
        Pass flag and bounded checker detail.
    """
    valid = bool(payload.get("valid"))
    return GradeResult(valid, json.dumps(payload, default=str)[:400])
