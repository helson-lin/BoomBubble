"""CLI for deterministic and explicitly cost-gated live Agent evaluations."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from boombuble.llm.factory import get_llm_client
from evals.agent_behavior.harness import (
    IMPLEMENTATION_FILES,
    behavior_baseline_regressions,
    run_behavior_suite,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CORPUS = ROOT / "evals" / "agent_behavior" / "v1.json"


def _git_metadata() -> tuple[str, str]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        state = subprocess.run(
            ["git", "diff", "--no-ext-diff", "--binary", "HEAD", "--", *IMPLEMENTATION_FILES],
            cwd=ROOT,
            check=True,
            capture_output=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return "unknown", "unknown"
    return commit or "unknown", hashlib.sha256(state).hexdigest() if state else "clean"


def _read_json(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return payload


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("replay", "live"), default="replay")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--fail-on-regression", action="store_true")
    parser.add_argument("--provider")
    parser.add_argument("--model")
    parser.add_argument("--input-price-per-1k", type=float)
    parser.add_argument("--output-price-per-1k", type=float)
    parser.add_argument(
        "--allow-live-cost",
        action="store_true",
        help="Acknowledge that live mode can spend configured LLM credits.",
    )
    return parser


async def _run(args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    if args.mode == "live" and not args.allow_live_cost:
        raise ValueError("live mode requires --allow-live-cost")
    if args.mode == "live" and not args.model:
        raise ValueError("live mode requires an explicit --model for comparable reports")
    if (args.input_price_per_1k is None) != (args.output_price_per_1k is None):
        raise ValueError("provide both live input and output prices, or neither")

    client = get_llm_client(args.provider) if args.mode == "live" else None
    baseline = _read_json(args.baseline)
    pricing = None
    if args.input_price_per_1k is not None:
        pricing = {
            "input_per_1k_tokens": max(0.0, args.input_price_per_1k),
            "output_per_1k_tokens": max(0.0, args.output_price_per_1k),
        }
    commit, tree_hash = _git_metadata()
    report = await run_behavior_suite(
        corpus_path=args.corpus.resolve(),
        repo_root=ROOT,
        mode=args.mode,
        live_client=client,
        provider=args.provider,
        model=args.model,
        git_commit=commit,
        working_tree_sha256=tree_hash,
        llm_pricing=pricing,
        baseline=baseline,
    )
    regressions = (
        behavior_baseline_regressions(report, baseline)
        if args.fail_on_regression and baseline is not None
        else []
    )
    report["regressions"] = regressions
    report["passed"] = bool(report["passed"] and not regressions)
    if regressions:
        report["failures"] = [*report.get("failures", []), *regressions]
    return report, regressions


def main() -> int:
    args = _parser().parse_args()
    report, _regressions = asyncio.run(_run(args))
    if args.output is not None:
        output = args.output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    print(
        json.dumps(
            {
                "suite": report["suite"],
                "mode": report["mode"],
                "passed": report["passed"],
                "failures": report["failures"],
                "metrics": report["metrics"],
                "output": str(args.output.resolve()) if args.output else None,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
