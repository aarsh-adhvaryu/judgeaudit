from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
     
from . import __version__
from .compare import write_comparison
from .dashboard import build_dashboard
from .config import load_config
from .judges import JudgeError
from .metrics import compute_with_splits
from .recommend import write_recommendation
from .report import write_reports
from .runner import run_audit


def _cmd_run(args) -> int:
    cfg = load_config(args.config, args.set)
    if args.run_name:
        cfg["run_name"] = args.run_name
    if args.cache:
        cfg["cache"] = args.cache
    summary = run_audit(
        cfg,
        split=args.split,
        dry_run=args.dry_run,
        limit_items=args.limit_items,
        use_cache=not args.no_cache,
    )
    if summary.get("dry_run"):
        return 0
    if summary["run"].get("aborted"):
        return 3  # judge server went away mid-run; safe to restart it and run again
    return 1 if args.gate and not summary["passed"] else 0


def _cmd_report(args) -> int:
    """Re-score finished runs from their saved verdicts: no judge calls."""
    code = 0
    new_thresholds = load_config(args.config)["thresholds"] if args.config else None
    for run_dir in map(Path, args.run_dir):
        old = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        with open(run_dir / "results.jsonl", encoding="utf-8") as handle:
            rows = [json.loads(line) for line in handle if line.strip()]
        thresholds = new_thresholds or {c["metric"]: {c["op"]: c["limit"]} for c in old["checks"]}
        split = old["run"].get("split", "all")
        summary = compute_with_splits(rows, thresholds, old["run"], split=split if "splits" in old else "none")
        write_reports(summary, run_dir)
        print(f"[judgeaudit] {run_dir.name}: {summary['verdict']}")
        if args.gate and not summary["passed"]:
            code = 1
    return code


def _cmd_compare(args) -> int:
    n = write_comparison(args.runs_dir, args.out, include_mock=args.include_mock)
    print(f"[judgeaudit] compared {n} runs: {Path(args.out) / 'comparison.md'}")
    return 0


def _cmd_recommend(args) -> int:
    result = write_recommendation(args.runs_dir, args.out, include_mock=args.include_mock)
    for ref, picked in result["chosen"].items():
        c = picked["cheapest_trusted"] or picked["best"]
        state = "passes every dev check" if picked["cheapest_trusted"] else "closest (no set-up passed every dev check)"
        print(f"[judgeaudit] reference {ref}: {c['model']} / {c['prompt']} / guard {c['guard']} ({state})")
    print(f"[judgeaudit] compared {len(result['candidates'])} set-ups: {Path(args.out) / 'recommendation.md'}")
    return 0


def _cmd_dashboard(args) -> int:
    n = build_dashboard(args.runs_dir, args.out, include_mock=args.include_mock)
    print(f"[judgeaudit] dashboard with {n} set-ups: {args.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="judgeaudit",
        description="Audit an LLM-as-judge against known-ground-truth test cases.",
    )
    parser.add_argument("--version", action="version", version=f"judgeaudit {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run an audit and write a reliability card")
    run.add_argument("-c", "--config", required=True)
    run.add_argument("--split", choices=("all", "dev", "heldout"), default="all",
                     help="tune prompts on dev, report on heldout")
    run.add_argument("--dry-run", action="store_true", help="count calls and tokens, call nothing")
    run.add_argument("--limit-items", type=int, help="only the first N base items")
    run.add_argument("--run-name", help="override run_name from the config")
    run.add_argument("--cache", help="override the cache path from the config")
    run.add_argument("--gate", action="store_true", help="exit 1 when a threshold fails (for CI)")
    run.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                     help="override a config value, e.g. --set prompt_style=naive --set judge.temperature=0.7")
    run.add_argument("--no-cache", action="store_true",
                     help="neither read nor write the verdict cache (for speed measurements)")
    run.set_defaults(func=_cmd_run)

    compare = sub.add_parser("compare", help="put several finished runs side by side")
    compare.add_argument("runs_dir", nargs="?", default="runs")
    compare.add_argument("--out", default="results", help="folder for comparison.md and comparison.csv")
    compare.add_argument("--include-mock", action="store_true")
    compare.set_defaults(func=_cmd_compare)

    rec = sub.add_parser("recommend", help="pick the cheapest trustworthy set-up on dev, report it on held-out")
    rec.add_argument("runs_dir", nargs="?", default="runs")
    rec.add_argument("--out", default="results")
    rec.add_argument("--include-mock", action="store_true")
    rec.set_defaults(func=_cmd_recommend)

    dash = sub.add_parser("dashboard", help="write a self-contained HTML dashboard of every audit")
    dash.add_argument("runs_dir", nargs="?", default="runs")
    dash.add_argument("--out", default="results/dashboard.html")
    dash.add_argument("--include-mock", action="store_true")
    dash.set_defaults(func=_cmd_dashboard)

    report = sub.add_parser("report", help="rebuild the card from a finished run, optionally with new thresholds")
    report.add_argument("run_dir", nargs="+", help="one or more run folders")
    report.add_argument("-c", "--config", help="take thresholds from this config instead")
    report.add_argument("--gate", action="store_true")
    report.set_defaults(func=_cmd_report)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, FileNotFoundError, JudgeError) as exc:
        print(f"judgeaudit: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
