"""Report which harness benchmarks are runnable in this checkout."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

from meta_harness.env import load_env
from meta_harness.evalbench import bfcl

_PROVIDERS = {
    "opencode": ("OPENCODE_API_KEY", "OPENCODE_MODEL", "deepseek-v4.1-flash"),
    "anthropic": ("ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "claude-sonnet-4-5"),
    "local": ("LOCAL_API_KEY", "LOCAL_MODEL", ""),
    "openrouter": (
        "OPENROUTER_API_KEY",
        "OPENROUTER_MODEL",
        "openrouter/free",
    ),
}


def main(argv=None) -> int:
    """Print a harness readiness report.

    Parameters
    ----------
    argv : list of str or None
        Command line arguments.

    Returns
    -------
    int
        Zero after the report is printed.
    """
    args = parse_args(argv)
    report = build_report(args.runs_dir)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print_lines(report)
    return 0


def parse_args(argv):
    """Parse readiness report arguments.

    Parameters
    ----------
    argv : list of str or None
        Command line arguments.

    Returns
    -------
    argparse.Namespace
        Parsed arguments.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-dir", default="runs", help="artifact root")
    parser.add_argument("--json", action="store_true", help="machine output")
    return parser.parse_args(argv)


def build_report(runs_dir) -> dict:
    """Collect the runnable-suite and latest-result state.

    Parameters
    ----------
    runs_dir : str
        Directory holding campaign artifact directories.

    Returns
    -------
    dict
        Commit, provider, suite, Docker, and latest-run state.
    """
    load_env()
    report = {"commit": commit_hash(), "provider": provider_status()}
    report["bfcl"] = bfcl_status()
    report["docker"] = shutil.which("docker") is not None
    report["latest_run"] = latest_run(Path(runs_dir))
    return report


_COMMIT_ARGS = ["git", "rev-parse", "--short", "HEAD"]


def commit_hash() -> str:
    """Return the current short commit hash.

    Parameters
    ----------
    None

    Returns
    -------
    str
        Commit hash, or an empty string outside a repository.
    """
    try:
        result = subprocess.run(_COMMIT_ARGS, capture_output=True, text=True)
    except OSError:
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def provider_status() -> dict:
    """Return the configured provider, model, and key presence.

    Parameters
    ----------
    None

    Returns
    -------
    dict
        Provider name, model, and whether a key is set.
    """
    name = os.getenv("HARNESS_PROVIDER", "openrouter").strip().lower()
    if name in ("opencode", "opencode-go", "go"):
        name = "opencode"
    key, model, default = _PROVIDERS.get(name, _PROVIDERS["openrouter"])
    payload = {"name": name, "model": os.getenv(model, default)}
    payload["key"] = bool(os.getenv(key))
    return payload


def bfcl_status() -> dict:
    """Return whether the official BFCL checker and data are available.

    Parameters
    ----------
    None

    Returns
    -------
    dict
        Installation flag, data root, and category count.
    """
    status = {"installed": False, "data_root": "", "categories": 0}
    try:
        root = bfcl.data_root()
    except RuntimeError:
        return status
    status.update(_bfcl_root(root))
    return status


def _bfcl_root(root: Path) -> dict:
    """Describe one BFCL data root.

    Parameters
    ----------
    root : pathlib.Path
        BFCL data directory.

    Returns
    -------
    dict
        Installation flag, path, and single-turn category count.
    """
    count = _category_count(root)
    return {"installed": True, "data_root": str(root), "categories": count}


def _category_count(root: Path) -> int:
    """Count the single-turn split files present in a data root.

    Parameters
    ----------
    root : pathlib.Path
        BFCL data directory.

    Returns
    -------
    int
        Number of supported single-turn categories on disk.
    """
    paths = [
        Path(root) / f"BFCL_v4_{name}.json"
        for name in bfcl.SINGLE_TURN_CATEGORIES
    ]
    return sum(path.exists() for path in paths)


def latest_run(runs_dir: Path):
    """Return the newest campaign summary, or None.

    Parameters
    ----------
    runs_dir : pathlib.Path
        Directory holding campaign directories.

    Returns
    -------
    dict or None
        Selected summary fields.
    """
    paths = sorted(
        Path(runs_dir).glob("*/summary.json"),
        key=_mtime,
        reverse=True,
    )
    if not paths:
        return None
    return _run_summary(paths[0])


def _mtime(path: Path) -> float:
    """Return a file modification time.

    Parameters
    ----------
    path : pathlib.Path
        File path.

    Returns
    -------
    float
        Modification timestamp.
    """
    return path.stat().st_mtime


def _run_summary(path: Path) -> dict:
    """Read one summary and flatten the fields worth printing.

    Parameters
    ----------
    path : pathlib.Path
        Summary JSON path.

    Returns
    -------
    dict
        Selected campaign fields.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    payload = {"path": str(path.parent)}
    payload.update(_run_core(data))
    payload.update(_run_cost(data))
    return payload


def _run_core(data: dict) -> dict:
    """Select the rate fields of a campaign summary.

    Parameters
    ----------
    data : dict
        Parsed summary.

    Returns
    -------
    dict
        Benchmark, model, repeats, and rates.
    """
    payload = {"benchmark": data.get("benchmark"), "model": data.get("model")}
    payload["repeats"] = data.get("repeats")
    payload["citable"] = data.get("citable")
    payload["baseline"] = data.get("baseline", {}).get("mean")
    payload["harness"] = data.get("harness", {}).get("mean")
    payload["delta"] = data.get("paired", {}).get("mean")
    return payload


def _run_cost(data: dict) -> dict:
    """Select the harness cost fields of a campaign summary.

    Parameters
    ----------
    data : dict
        Parsed summary.

    Returns
    -------
    dict
        Prompt tokens, completion tokens, and elapsed time.
    """
    cost = data.get("cost", {}).get("harness", {})
    payload = {"prompt_tokens": cost.get("prompt_tokens")}
    payload["completion_tokens"] = cost.get("completion_tokens")
    payload["elapsed"] = cost.get("elapsed")
    return payload


def print_lines(report: dict) -> None:
    """Print a human-readable readiness report.

    Parameters
    ----------
    report : dict
        Report from ``build_report``.

    Returns
    -------
    None
        The report is printed.
    """
    provider = report["provider"]
    print(f"commit {report['commit'] or 'unknown'}")
    print(_provider_line(provider))
    print(_bfcl_line(report["bfcl"]))
    print(f"docker {'available' if report['docker'] else 'missing'}")
    print(_run_line(report["latest_run"]))


def _provider_line(provider: dict) -> str:
    """Render the provider line.

    Parameters
    ----------
    provider : dict
        Provider status.

    Returns
    -------
    str
        Human-readable provider line.
    """
    key = "set" if provider["key"] else "missing"
    return f"provider {provider['name']} model {provider['model']} key {key}"


def _bfcl_line(status: dict) -> str:
    """Render the BFCL status line.

    Parameters
    ----------
    status : dict
        BFCL status.

    Returns
    -------
    str
        Human-readable BFCL line.
    """
    if not status["installed"]:
        return "bfcl missing (pip install -e '.[bfcl]')"
    return f"bfcl {status['categories']} categories at {status['data_root']}"


def _run_line(run) -> str:
    """Render the latest campaign line.

    Parameters
    ----------
    run : dict or None
        Latest run summary.

    Returns
    -------
    str
        Human-readable campaign line.
    """
    if not run:
        return "latest run none"
    text = f"latest {run['path']} {run['benchmark']} repeats={run['repeats']}"
    text += f" model={run['model']} citable={run['citable']}"
    text += f" baseline={run['baseline']} harness={run['harness']}"
    text += f" delta={run['delta']} tokens={run['prompt_tokens']}"
    return text


if __name__ == "__main__":
    raise SystemExit(main())
