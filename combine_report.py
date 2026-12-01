import json
from pathlib import Path

from src.judgeaudit.metrics import compute_with_splits
from src.judgeaudit.report import write_reports


QA = Path("runs/local-qa-qwen25-7b/results.jsonl")
GSM8K = Path("runs/local-gsm8k-qwen25-7b/results.jsonl")

def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


qa_rows = load_jsonl(QA)
gsm8k_rows = load_jsonl(GSM8K)

rows = qa_rows + gsm8k_rows

print(f"QA rows: {len(qa_rows)}")
print(f"GSM8K rows: {len(gsm8k_rows)}")
print(f"Combined rows: {len(rows)}")

# Use the same thresholds as the existing QA run.
old_summary = json.loads(
    Path("runs/local-qa-qwen25-7b/summary.json").read_text(encoding="utf-8")
)

thresholds = {
    check["metric"]: {check["op"]: check["limit"]}
    for check in old_summary["checks"]
}

run_info = dict(old_summary["run"])
run_info["run_name"] = "combined-qa-gsm8k-qwen25-7b"
run_info["task"] = "qa+gsm8k"
run_info["suite"] = "QA v1 + GSM8K 100 v1"
run_info["suite_sha256"] = "combined"
run_info["n_calls"] = len(rows)
run_info["new_calls"] = len(rows)
run_info["cached_calls"] = 0
run_info["failed_calls"] = sum(1 for r in rows if r.get("error"))
run_info["meta"] = {
    "combined_from": [
        "local-qa-qwen25-7b",
        "local-gsm8k-qwen25-7b",
    ]
}

summary = compute_with_splits(
    rows,
    thresholds,
    run_info,
    seed=0,
    split="all",
)

out_dir = Path("runs/combined-qa-gsm8k-qwen25-7b")
out_dir.mkdir(parents=True, exist_ok=True)

with open(out_dir / "results.jsonl", "w", encoding="utf-8") as f:
    for row in rows:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")

write_reports(summary, out_dir)

print()
print(f"VERDICT: {summary['verdict']}")
print(f"ITEMS: {summary['n_items']}")
print(f"ROWS: {summary['n_rows']}")
print(f"REPORT: {out_dir / 'report.html'}")