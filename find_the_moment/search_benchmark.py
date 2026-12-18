"""Fixed search callback replay. Only the disposable copy receives events and clips."""

import argparse
import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np

MIT = "3c949493a2299bfc522cdc18"
NASA = "f290ad9f1dee714d049f1204"
QUERIES = [
    (MIT, "What is one necessary component of deep learning?"),
    (NASA, "oxygen in spaceflight"),
    (MIT, "What percentage of the grade is a final project?"),
    (NASA, "Where can I find NASA podcasts?"),
]


def snapshot(source, root, queries):
    with (
        sqlite3.connect(source.as_uri() + "/catalog.sqlite3?mode=ro", uri=True) as src,
        sqlite3.connect(root / "catalog.sqlite3") as db,
    ):
        src.backup(db)
        for rid in dict.fromkeys(rid for rid, _ in queries):
            row = db.execute(
                "SELECT directory,active_index FROM recordings WHERE id=?", (rid,)
            ).fetchone()
            if not row or not row[1]:
                raise ValueError(f"Missing benchmark excerpt {rid}. See docs/search-review.md")
            folder, index = map(Path, row)
            shutil.copytree(folder, root / rid)
            db.execute(
                "UPDATE recordings SET directory=?, active_index=? WHERE id=?",
                (str(root / rid), str(root / rid / index.name), rid),
            )
        db.execute("DELETE FROM events")


def replay(root, rounds, queries):
    os.environ.update(
        MEDIA_LIBRARY_DIR=str(root),
        GRADIO_TEMP_DIR=str(root / "clips"),
        GRADIO_ANALYTICS_ENABLED="False",
        FTM_SHOW_SUGGESTIONS="true",
        CONFIDENCE_SUGGESTIONS_FLAG_NAME="",
    )
    from . import web
    from .events import read

    rows = []
    for i, (rid, q) in enumerate([queries[0]] + queries * rounds):
        started = perf_counter()
        result = web.search(q, [rid], "Spoken content", "Hybrid + reranker", 6, 5, "Explanation", 3)
        elapsed = 1000 * (perf_counter() - started)
        event = read(web.ENGINE.store)[-1]
        assert (
            event["event_name"] == "search_completed"
            and event["effective_ranking_method"] == "Hybrid + reranker"
        )
        if rid == MIT and not result[4]["value"]:
            raise RuntimeError("Video clip preparation failed")
        rows.append(
            dict(
                query=q,
                rid=rid,
                cold=i == 0,
                total_ms=elapsed,
                stages={k: v for k, v in event.items() if k.endswith("_ms")},
                cache_hits={k: v for k, v in event.items() if k.endswith("_cache_hit")},
                ranking=[[h["start"], h["end"], h["rerank_score"]] for h in result[0]],
            )
        )
        print(i, round(elapsed, 2), event.get("retrieval_ms"), flush=True)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--library", type=Path, default=Path(os.getenv("MEDIA_LIBRARY_DIR", "recording_library"))
    )
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--mit-only", action="store_true", help="Run with just the local MIT demo")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("Use at least one round.")
    queries = [entry for entry in QUERIES if not args.mit_only or entry[0] == MIT]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        snapshot(args.library.resolve(), root, queries)
        rows = replay(root, args.rounds, queries)
    if args.compare and args.output.resolve() == args.compare.resolve():
        parser.error("Use separate output and comparison files.")
    args.output.write_text(json.dumps(rows, indent=2))
    for label, group in [("cold", rows[:1]), ("warm", rows[1:])]:
        print(
            label,
            len(group),
            "median/P95 ms",
            np.percentile([r["total_ms"] for r in group], [50, 95]),
        )
    if args.compare:
        baseline = json.loads(args.compare.read_text())
        for before, after in zip(baseline, rows, strict=True):
            assert before["query"] == after["query"] and before["rid"] == after["rid"]
            np.testing.assert_allclose(before["ranking"], after["ranking"], rtol=0, atol=1e-6)
        print("All ordered intervals and scores match within 1e-6.")


if __name__ == "__main__":
    main()
