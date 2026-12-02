"""Check that recorded evidence supports each candidate's claims."""

import hashlib
import json
import os
import re
from pathlib import Path

from .models import Candidate
from .models import SearchConfig

MODES = ("off", "advisory", "enforce")
VERIFIED = "verified"
UNVERIFIED = "unverified"
CONTRADICTED = "contradicted"
_CLAIM = re.compile(
    r"\b(?:score|accuracy|pass\s+rate)\D{0,12}(\d+(?:\.\d+)?)\s*(%?)",
    re.IGNORECASE,
)


def mode() -> str:
    """Return the configured evidence-graph mode.

    Parameters
    ----------
    None

    Returns
    -------
    str
        One of ``off``, ``advisory``, or ``enforce``.
    """
    value = os.getenv("HARNESS_EVIDENCE_GRAPH", "advisory").strip()
    return value.lower() if value.lower() in MODES else "advisory"


def check_candidate(
    candidate: Candidate,
    history: list[Candidate],
    config: SearchConfig,
) -> dict:
    """Build the evidence graph and evaluate every rule.

    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.
    history : list[Candidate]
        Earlier records.
    config : SearchConfig
        Search configuration.

    Returns
    -------
    dict
        Graph data, findings, and verdict.
    """
    graph = build_graph(candidate, history)
    findings = evaluate(graph, candidate, config)
    return {
        "candidate_id": candidate.candidate_id,
        "verdict": verdict(findings),
        "findings": findings,
        **graph,
    }


def build_graph(candidate: Candidate, history: list[Candidate]) -> dict:
    """Build claim, artifact, and edge nodes for one candidate.

    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.
    history : list[Candidate]
        Earlier records.

    Returns
    -------
    dict
        Graph nodes and edges.
    """
    graph = {"artifact": artifact_id(candidate)}
    graph["claims"] = claim_nodes(candidate.proposal)
    graph["tests"] = test_nodes(candidate.review)
    graph["duplicates"] = duplicate_ids(candidate, history)
    graph["prior_artifacts"] = prior_artifacts(history)
    graph["values"] = artifact_values(candidate)
    graph["edges"] = edges(candidate, history)
    return graph


def edges(candidate: Candidate, history: list[Candidate]) -> list[dict]:
    """Return claim, provenance, and duplicate edges.

    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.
    history : list[Candidate]
        Earlier records.

    Returns
    -------
    list[dict]
        Typed edges between claims and artifacts.
    """
    links = _claim_edges(candidate)
    links.extend(_duplicate_edges(candidate, history))
    return links


def _claim_edges(candidate: Candidate) -> list[dict]:
    """Return one supports edge per stated claim.

    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.

    Returns
    -------
    list[dict]
        Claim-to-artifact edges.
    """
    return [
        {"from": item["id"], "to": "artifact", "kind": "supports"}
        for item in claim_nodes(candidate.proposal)
    ]


def _duplicate_edges(
    candidate: Candidate, history: list[Candidate]
) -> list[dict]:
    """Return one duplicate edge per earlier identical proposal.
    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.
    history : list[Candidate]
        Earlier records.

    Returns
    -------
    list[dict]
        Candidate-to-candidate edges.
    """
    return [
        {"from": candidate.candidate_id, "to": item, "kind": "duplicate_of"}
        for item in duplicate_ids(candidate, history)
    ]


def claim_nodes(text: str) -> list[dict]:
    """Return metric claims stated in a proposal.

    Parameters
    ----------
    text : str
        Proposal text.

    Returns
    -------
    list[dict]
        Claim nodes with numeric values.
    """
    matches = list(_CLAIM.finditer(text or ""))
    return [_claim_node(index, match) for index, match in enumerate(matches)]


def _claim_node(index: int, match: "re.Match[str]") -> dict:
    """Build one claim node from a regular-expression match.

    Parameters
    ----------
    index : int
        Claim position.
    match : re.Match
        Metric match.

    Returns
    -------
    dict
        Claim node with its numeric value.
    """
    return {
        "id": f"claim-{index}",
        "text": match.group(0),
        "value": float(match.group(1)),
        "percent": bool(match.group(2)),
    }


def test_nodes(review: dict) -> list[dict]:
    """Return reviewer test nodes with an activity flag.

    Parameters
    ----------
    review : dict
        Parsed reviewer output.

    Returns
    -------
    list[dict]
        Test nodes.
    """
    values = review.get("tests") or []
    if not isinstance(values, list):
        return []
    return [
        {"id": f"test-{index}", "active": _active(source)}
        for index, source in enumerate(values)
        if isinstance(source, str) and source.strip()
    ]


def _active(source: str) -> bool:
    """Report whether a reviewer test calls or reads a value.

    Parameters
    ----------
    source : str
        Reviewer test source.

    Returns
    -------
    bool
        ``True`` when an assertion is not a bare constant.
    """
    parts = source.split("assert", 1)
    if len(parts) < 2:
        return False
    return "(" in parts[1] or "." in parts[1]


def artifact_values(candidate: Candidate) -> list[float]:
    """Collect every numeric artifact value for claim resolution.

    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.

    Returns
    -------
    list[float]
        Recorded numeric values.
    """
    values: list[float] = []
    for source in _value_sources(candidate):
        _collect(source, values)
    return values


def _value_sources(candidate: Candidate) -> tuple:
    """Return the artifact fields searched for recorded values.

    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.

    Returns
    -------
    tuple
        Score, dynamic test, and gate records.
    """
    return (
        candidate.score,
        candidate.dynamic_test,
        candidate.gate1,
        candidate.gate2,
    )


def _collect(value: object, sink: list[float]) -> None:
    """Collect numeric values from a nested artifact structure.

    Parameters
    ----------
    value : object
        Artifact value.
    sink : list[float]
        Collector mutated in place.

    Returns
    -------
    None
        Values are appended to the collector.
    """
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        sink.append(float(value))
    elif isinstance(value, dict):
        _collect_dict(value, sink)
    elif isinstance(value, (list, tuple)):
        _collect_list(value, sink)


def _collect_dict(value: dict, sink: list[float]) -> None:
    """Collect values from a nested mapping.

    Parameters
    ----------
    value : dict
        Artifact mapping.
    sink : list[float]
        Collector mutated in place.

    Returns
    -------
    None
        Values are appended to the collector.
    """
    for item in value.values():
        _collect(item, sink)


def _collect_list(value: list | tuple, sink: list[float]) -> None:
    """Collect values from a nested sequence.

    Parameters
    ----------
    value : list or tuple
        Artifact sequence.
    sink : list[float]
        Collector mutated in place.

    Returns
    -------
    None
        Values are appended to the collector.
    """
    for item in value:
        _collect(item, sink)


def manifest_nodes(config: SearchConfig) -> list[dict]:
    """Return the gate 1 and gate 2 manifest nodes.

    Parameters
    ----------
    config : SearchConfig
        Search configuration.

    Returns
    -------
    list[dict]
        Manifest nodes with content hashes.
    """
    return [
        _manifest_node("gate1", config.task_manifest),
        _manifest_node("gate2", config.final_task_manifest),
    ]


def _manifest_node(gate: str, path: str | None) -> dict:
    """Build one manifest node from a path.

    Parameters
    ----------
    gate : str
        Gate name.
    path : str or None
        Manifest path.

    Returns
    -------
    dict
        Manifest node with a content hash when the file exists.
    """
    if not path:
        return {"gate": gate, "path": None, "hash": None}
    file = Path(path)
    digest = _digest(file) if file.is_file() else None
    return {"gate": gate, "path": str(path), "hash": digest}


def _digest(path: Path) -> str | None:
    """Return a manifest content hash.

    Parameters
    ----------
    path : pathlib.Path
        Manifest path.

    Returns
    -------
    str or None
        SHA-256 digest, or ``None`` when the file cannot be read.
    """
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def artifact_id(candidate: Candidate) -> str:
    """Return a stable identifier for a candidate artifact.

    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.

    Returns
    -------
    str
        Short hash of the proposal and recorded scores.
    """
    fields = [
        candidate.proposal,
        candidate.score,
        candidate.gate1.get("score"),
        candidate.gate2.get("score"),
    ]
    payload = json.dumps(fields, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def duplicate_ids(candidate: Candidate, history: list[Candidate]) -> list[str]:
    """Return earlier candidates with an identical proposal.

    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.
    history : list[Candidate]
        Earlier records.

    Returns
    -------
    list[str]
        Matching candidate identifiers.
    """
    digest = _sha(candidate.proposal)
    return [
        item.candidate_id for item in history if _sha(item.proposal) == digest
    ]


def _sha(text: str) -> str:
    """Return a SHA-256 digest for text.

    Parameters
    ----------
    text : str
        Proposal text.

    Returns
    -------
    str
        Hex digest.
    """
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def prior_artifacts(history: list[Candidate]) -> list[dict]:
    """Return artifact identifiers from earlier candidates.

    Parameters
    ----------
    history : list[Candidate]
        Earlier records.

    Returns
    -------
    list[dict]
        Artifact and candidate identifiers.
    """
    return [
        {"artifact": artifact_id(item), "candidate_id": item.candidate_id}
        for item in history
    ]


def evaluate(
    graph: dict, candidate: Candidate, config: SearchConfig
) -> list[dict]:
    """Run every deterministic rule against one graph.

    Parameters
    ----------
    graph : dict
        Candidate evidence graph.
    candidate : Candidate
        Finalized candidate.
    config : SearchConfig
        Search configuration.

    Returns
    -------
    list[dict]
        One finding per rule.
    """
    return [
        claim_finding(graph),
        provenance_finding(graph, candidate, config),
        rerun_finding(candidate),
        test_finding(graph, candidate, config),
        reuse_finding(graph, candidate),
    ]


def verdict(findings: list[dict]) -> str:
    """Reduce findings to a three-state verdict.

    Parameters
    ----------
    findings : list[dict]
        Rule findings.

    Returns
    -------
    str
        ``verified``, ``unverified``, or ``contradicted``.
    """
    statuses = {item["status"] for item in findings}
    if "fail" in statuses:
        return CONTRADICTED
    return UNVERIFIED if "warn" in statuses else VERIFIED


def _finding(rule: str, status: str, detail: str) -> dict:
    """Build one rule finding.

    Parameters
    ----------
    rule : str
        Rule name.
    status : str
        ``pass``, ``warn``, or ``fail``.
    detail : str
        Human-readable detail.

    Returns
    -------
    dict
        Finding record.
    """
    return {"rule": rule, "status": status, "detail": detail}


def _unresolved(claims: list[dict], values: list[float]) -> list[dict]:
    """Return claims that do not match any recorded value.

    Parameters
    ----------
    claims : list[dict]
        Claim nodes.
    values : list[float]
        Recorded artifact values.

    Returns
    -------
    list[dict]
        Unresolved claim nodes.
    """
    return [item for item in claims if not _resolves(item, values)]


def claim_finding(graph: dict) -> dict:
    """Check that stated metrics resolve to recorded values.

    Parameters
    ----------
    graph : dict
        Candidate evidence graph.

    Returns
    -------
    dict
        Claim-resolution finding.
    """
    claims = graph["claims"]
    if not claims:
        return _finding("claims", "pass", "no numeric claims stated")
    unresolved = _unresolved(claims, graph["values"])
    if not unresolved:
        return _finding("claims", "pass", "claims resolve to artifacts")
    detail = f"{len(unresolved)} claim(s) not in artifacts"
    return _finding("claims", "warn", detail)


def _resolves(claim: dict, values: list[float]) -> bool:
    """Report whether a claim matches a recorded artifact value.

    Parameters
    ----------
    claim : dict
        Claim node.
    values : list[float]
        Recorded artifact values.

    Returns
    -------
    bool
        ``True`` when the claim equals a recorded value.
    """
    number = claim["value"]
    number = number / 100.0 if claim["percent"] else number
    return any(abs(number - value) < 1e-9 for value in values)


def provenance_finding(
    graph: dict, candidate: Candidate, config: SearchConfig
) -> dict:
    """Check that the winning score traces to an independent gate.

    Parameters
    ----------
    graph : dict
        Candidate evidence graph.
    candidate : Candidate
        Finalized candidate.
    config : SearchConfig
        Search configuration.

    Returns
    -------
    dict
        Provenance finding.
    """
    if candidate.dynamic_test.get("final_passed") is not True:
        return _finding("provenance", "pass", "not a winner")
    if not _score_recorded(candidate):
        return _finding("provenance", "fail", "score has no gate record")
    return _manifest_finding(config)


def _score_recorded(candidate: Candidate) -> bool:
    """Report whether the candidate score appears in a gate record.

    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.

    Returns
    -------
    bool
        ``True`` when gate 1 or gate 2 recorded the same score.
    """
    score = candidate.score
    if score is None:
        return False
    recorded = (candidate.gate1.get("score"), candidate.gate2.get("score"))
    return any(
        _same_score(score, item) for item in recorded if item is not None
    )


def _same_score(first: float, second: float) -> bool:
    """Report whether two scores are equal within tolerance.

    Parameters
    ----------
    first : float
        First score.
    second : float
        Second score.

    Returns
    -------
    bool
        ``True`` when the scores match.
    """
    return abs(float(first) - float(second)) < 1e-9


def _manifest_finding(config: SearchConfig) -> dict:
    """Check that gate 2 does not reuse gate 1 evidence.

    Parameters
    ----------
    config : SearchConfig
        Search configuration.

    Returns
    -------
    dict
        Provenance finding for the gates.
    """
    first, second = manifest_nodes(config)
    if _same_manifest(first, second):
        return _finding("provenance", "fail", "gate 2 reuses manifest")
    if _same_command(config):
        return _finding("provenance", "fail", "gate 2 reuses the command")
    if not _independent(config):
        return _finding("provenance", "warn", "gate 2 is not independent")
    return _finding("provenance", "pass", "winning score is traceable")


def _same_manifest(first: dict, second: dict) -> bool:
    """Report whether two manifest nodes have the same content.

    Parameters
    ----------
    first : dict
        Gate 1 manifest node.
    second : dict
        Gate 2 manifest node.

    Returns
    -------
    bool
        ``True`` when both hashes exist and match.
    """
    if not first["hash"] or not second["hash"]:
        return False
    return first["hash"] == second["hash"]


def _same_command(config: SearchConfig) -> bool:
    """Report whether both gates use the same command.

    Parameters
    ----------
    config : SearchConfig
        Search configuration.

    Returns
    -------
    bool
        ``True`` when both commands are set and identical.
    """
    first = config.gate_command
    return bool(first and first == config.final_gate_command)


def _independent(config: SearchConfig) -> bool:
    """Report whether a separate gate 2 is configured.

    Parameters
    ----------
    config : SearchConfig
        Search configuration.

    Returns
    -------
    bool
        ``True`` when gate 2 has its own manifest or command.
    """
    return bool(config.final_task_manifest or config.final_gate_command)


def rerun_finding(candidate: Candidate) -> dict:
    """Check gate 2 reruns and gate agreement.

    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.

    Returns
    -------
    dict
        Rerun finding.
    """
    test = candidate.dynamic_test
    if test.get("disagreement") is True:
        return _finding("reruns", "fail", "gate 1 and gate 2 disagree")
    if test.get("consistent") is False:
        return _finding("reruns", "fail", "gate 2 reruns disagree")
    if test.get("consistent") is True:
        return _finding("reruns", "pass", "gate 2 reruns agree")
    return _rerun_missing(test)


def _rerun_missing(test: dict) -> dict:
    """Return the verdict for a candidate without rerun evidence.

    Parameters
    ----------
    test : dict
        Dynamic test record.

    Returns
    -------
    dict
        Rerun finding for a non-winner or an unverified winner.
    """
    if test.get("final_passed") is not True:
        return _finding("reruns", "pass", "not a winner")
    return _finding("reruns", "warn", "no rerun evidence")


def test_finding(
    graph: dict, candidate: Candidate, config: SearchConfig
) -> dict:
    """Check that reviewer tests exercise the claimed behavior.

    Parameters
    ----------
    graph : dict
        Candidate evidence graph.
    candidate : Candidate
        Finalized candidate.
    config : SearchConfig
        Search configuration.

    Returns
    -------
    dict
        Test-activity finding.
    """
    if not config.use_review_tests:
        return _finding("tests", "pass", "reviewer tests disabled")
    if candidate.dynamic_test.get("review_tests_passed") is False:
        return _finding("tests", "fail", "reviewer tests failed")
    return _test_activity(graph["tests"])


def _test_activity(tests: list[dict]) -> dict:
    """Return the verdict for recorded reviewer tests.

    Parameters
    ----------
    tests : list[dict]
        Test nodes.

    Returns
    -------
    dict
        Test-activity finding.
    """
    if not tests:
        return _finding("tests", "warn", "no reviewer tests recorded")
    if any(item["active"] for item in tests):
        return _finding("tests", "pass", "reviewer tests exercise behavior")
    return _finding("tests", "warn", "reviewer tests assert only constants")


def _reused_ids(graph: dict, candidate: Candidate) -> list[str]:
    """Return earlier candidates that recorded the same artifact.

    Parameters
    ----------
    graph : dict
        Candidate evidence graph.
    candidate : Candidate
        Finalized candidate.

    Returns
    -------
    list[str]
        Earlier candidate identifiers with the same artifact.
    """
    return [
        item["candidate_id"]
        for item in graph["prior_artifacts"]
        if item["artifact"] == graph["artifact"]
        and item["candidate_id"] != candidate.candidate_id
    ]


def reuse_finding(graph: dict, candidate: Candidate) -> dict:
    """Check for reused artifacts and duplicate proposals.

    Parameters
    ----------
    graph : dict
        Candidate evidence graph.
    candidate : Candidate
        Finalized candidate.

    Returns
    -------
    dict
        Artifact-reuse finding.
    """
    reused = _reused_ids(graph, candidate)
    if reused and candidate.dynamic_test.get("final_passed"):
        return _finding("reuse", "fail", f"artifact reused by {reused[0]}")
    if graph["duplicates"]:
        detail = f"duplicate proposal {graph['duplicates'][0]}"
        return _finding("reuse", "warn", detail)
    return _finding("reuse", "pass", "artifact and proposal are new")


def allows_ratchet(candidate: Candidate) -> bool:
    """Return whether the evidence verdict permits the ratchet.

    Parameters
    ----------
    candidate : Candidate
        Finalized candidate.

    Returns
    -------
    bool
        ``True`` unless enforcement is on and evidence is not verified.
    """
    if mode() != "enforce":
        return True
    return candidate.evidence.get("verdict") == VERIFIED


def public_verdict(candidate: Candidate) -> dict:
    """Return the redacted evidence summary safe for stage context.

    Parameters
    ----------
    candidate : Candidate
        Candidate with evidence data.

    Returns
    -------
    dict
        Verdict and rule names without artifact detail, or ``{}`` when the
        check did not run.
    """
    evidence = candidate.evidence or {}
    if not evidence:
        return {}
    return {
        "verdict": evidence.get("verdict", UNVERIFIED),
        "rules": [item.get("rule") for item in evidence.get("findings", [])],
    }
