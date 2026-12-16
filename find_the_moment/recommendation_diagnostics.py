"""Read-only local comparison of question generation on saved index generations."""

import argparse
import json
import os
import sqlite3
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

import numpy as np

from .models import Models
from .recommendations import generate, sample_passages

PARSE = {"missing_json", "malformed_json", "invalid_structure"}
NO_OUTPUT = {"no_template", "generation_error", "model_unavailable"}


def indexes(roots):
    seen = set()
    for root in roots:
        db = (root / "catalog.sqlite3").resolve()
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            for rid, title, folder in conn.execute(
                "SELECT id,title,active_index FROM recordings WHERE active_index IS NOT NULL ORDER BY created"
            ):
                path = Path(folder).resolve()
                if rid in seen or not path.is_relative_to(root.resolve()):
                    continue
                seen.add(rid)
                index = json.loads((path / "index.json").read_text())
                index.update(
                    recording={"id": rid},
                    vectors=np.load(path / "embeddings.npy", allow_pickle=False),
                )
                yield title, index


def rate(n, d):
    return round(n / d, 4) if d else None


def summarize(rows):
    events = [r for r in rows if r["reason"] not in NO_OUTPUT]
    counts = Counter(r["reason"] for r in rows if r["reason"])
    selected = sum(bool(r.get("selection")) for r in events)
    parsed = len(events) - sum(counts[k] for k in PARSE)
    recovered = sum(bool(r.get("rank")) for r in events)
    return dict(
        raw=len(events),
        parsed=parsed,
        parse_failures=len(events) - parsed,
        invalid_passage=counts["reference"],
        invalid_sentence=counts["invalid_sentence"],
        missing_evidence=counts["missing_evidence"],
        evidence_mismatch_rate=rate(counts["evidence_mismatch"], parsed),
        retrieval_failures=counts["not_recovered"],
        semantic_duplicate_rate=rate(counts["semantic_duplicate"], recovered),
        validated=sum("rank" in r for r in events),
        recovered=recovered,
        accepted=sum("score" in r for r in events),
        selected=selected,
        seconds=round(sum(r["seconds"] for r in rows), 6),
        reasons=dict(counts),
    )


def compare(title, index, models, strategy):
    rows = []
    start = time.perf_counter()
    result = generate(index, models, strategy=strategy, trace=rows)
    elapsed = time.perf_counter() - start
    for row in rows:
        row["seconds"] = round(row["seconds"], 7)
    groups = {
        source: summarize([r for r in rows if r["source"] == source])
        for source in ("model", "extractive")
    }
    selected = len(result["questions"])
    template_only = bool(selected and not groups["model"]["selected"])
    return dict(
        title=title,
        selected=selected,
        extractive_share=rate(groups["extractive"]["selected"], selected),
        extractive_only=template_only,
        empty=not selected,
        strategy=strategy,
        passages=len(index["passages"]),
        sampled=len(sample_passages(index)),
        pipeline_seconds=round(elapsed, 3),
        summary=groups,
        accepted=result["accepted"],
        rows=rows,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("libraries", nargs="*", type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="New private JSON file, includes questions and source titles",
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output path.")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["FTM_GENERATE_QUESTIONS"] = "1"
    models = Models()
    start = time.perf_counter()
    # Exclude one-time model loading from both latency samples.
    models.generate_text(
        "Water freezes at zero degrees Celsius.", "Write one question.", local_only=True
    )
    models.encode("Water", "SearchQuery")
    runs = []
    report = dict(
        model=os.getenv("TITLE_MODEL", "Qwen/Qwen2.5-0.5B-Instruct"),
        warmup_seconds=round(time.perf_counter() - start, 3),
        runs=runs,
    )
    roots = args.libraries or [Path(os.getenv("MEDIA_LIBRARY_DIR", "recording_library"))]
    for title, index in indexes(roots):
        for strategy in ("numbered", "single_json", "focused"):
            run = compare(title, index, models, strategy)
            runs.append(run)
            print(len(runs), strategy, "selected", run["selected"], flush=True)
    with open(os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        json.dump(report, out, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
