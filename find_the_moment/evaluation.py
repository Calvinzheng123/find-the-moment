"""User-labeled temporal retrieval evaluation; never fabricate ground truth."""

import csv
import hashlib
import json
import math
import os
import statistics
import time
from pathlib import Path

import numpy as np

from .core import (
    PASSAGE_SECONDS,
    SEARCH_METHODS,
    SHORT_PASSAGE_SECONDS,
    evidence_score,
    passes_cutoff,
)

BENCHMARK_VARIANTS = (
    (PASSAGE_SECONDS, "Explanation"),
    (SHORT_PASSAGE_SECONDS, "Explanation"),
    (SHORT_PASSAGE_SECONDS, "Setup and conclusion"),
)
BENCHMARK_PADDING = 3


def overlap(start, end, a, b):
    return max(0, min(end, b) - max(start, a))


def validate_cases(data, store):
    if not isinstance(data, list) or not data:
        raise ValueError("Evaluation JSON must be a nonempty list of labeled queries.")
    for i, c in enumerate(data, 1):
        if not isinstance(c, dict) or not str(c.get("query", "")).strip():
            raise ValueError(f"Case {i} needs a query.")
        rid = c.get("recording_id")
        recording = store.get(rid)
        if not isinstance(c.get("present", True), bool):
            raise ValueError(f"Case {i}: present must be true or false.")
        if c.get("present", True):
            a, b = float(c["expected_start"]), float(c["expected_end"])
            if (
                not math.isfinite(a)
                or not math.isfinite(b)
                or not 0 <= a < b <= recording["duration"]
            ):
                raise ValueError(f"Case {i}: target interval is invalid.")
    return data


def temporal_hit(passage, case):
    if passage["start"] is None or passage["recording_id"] != case["recording_id"]:
        return False
    a, b = float(case["expected_start"]), float(case["expected_end"])
    start, end = passage["start"], passage["end"]
    return overlap(start, end, a, b) >= 0.25 * min(end - start, b - a) if end > start else False


def score_hits(hits, case, shortlist=None):
    first = hits[0] if hits else None
    clip_seconds = (
        first["play_end"] - first["play_start"]
        if first and first["play_start"] is not None
        else None
    )
    if not case.get("present", True):
        return dict(
            candidate_hit20=None,
            hit1=None,
            hit3=None,
            mrr3=None,
            context_coverage=None,
            first_clip_seconds=clip_seconds,
            miss_stage=None,
            returned_for_absent_query=len(hits),
        )
    a, b = float(case["expected_start"]), float(case["expected_end"])
    ranks = [i for i, p in enumerate(hits[:3], 1) if temporal_hit(p, case)]
    candidate_hit20 = (
        int(any(temporal_hit(p, case) for p in shortlist[:20])) if shortlist is not None else None
    )
    hit1 = int(1 in ranks)
    coverage = 0.0
    if first and first["play_start"] is not None and first["recording_id"] == case["recording_id"]:
        coverage = overlap(first["play_start"], first["play_end"], a, b) / (b - a)
    if candidate_hit20 is None:
        stage = None
    elif not candidate_hit20:
        stage = "retrieval"
    elif not hit1:
        stage = "ranking"
    else:
        stage = "playback" if coverage < 0.95 else "complete"
    return dict(
        candidate_hit20=candidate_hit20,
        hit1=hit1,
        hit3=int(bool(ranks)),
        mrr3=1 / ranks[0] if ranks else 0,
        context_coverage=coverage,
        first_clip_seconds=clip_seconds,
        miss_stage=stage,
        returned_for_absent_query=None,
    )


def passage_record(passage):
    fields = (
        "recording_id",
        "start",
        "end",
        "play_start",
        "play_end",
        "similarity",
        "keyword_score",
        "rerank_score",
    )
    return {field: passage[field] for field in fields if field in passage}


def top_five(hits, case):
    rank = (
        next((i for i, p in enumerate(hits[:5], 1) if temporal_hit(p, case)), None)
        if case.get("present", True)
        else None
    )
    metrics = dict(
        hit5=int(bool(rank)),
        recall5=int(bool(rank)),
        mrr5=1 / rank if rank else 0,
        ndcg5=1 / math.log2(1 + rank) if rank else 0,
    )
    return metrics if case.get("present", True) else dict.fromkeys(metrics)


def collect_queries(engine, cases, scope, methods, variants, split, progress):
    records = []
    total = len(cases) * len(methods) * len(variants)
    for seconds, strategy in variants:
        for method in methods:
            settings = dict(
                count=5 if split == "library" else 3,
                strategy=strategy,
                padding=BENCHMARK_PADDING,
                passage_seconds=seconds,
            )
            # Warm the model and any alternate passage index before timing.
            engine.search(cases[0]["query"], scope, "Spoken content", method, **settings)
            for case in cases:
                shortlist = []
                hits, elapsed, warnings = engine.search(
                    case["query"], scope, "Spoken content", method, shortlist=shortlist, **settings
                )
                if (
                    split != "library"
                    and "Reranker unavailable; returned hybrid retrieval results." in warnings
                ):
                    raise RuntimeError("Benchmark requires a working reranker for all queries.")
                records.append(
                    dict(
                        split=split,
                        case_id=case.get("id"),
                        category=case.get("category"),
                        query=case["query"],
                        recording_id=case["recording_id"],
                        present=case.get("present", True),
                        expected_start=case.get("expected_start"),
                        expected_end=case.get("expected_end"),
                        method=method,
                        passage_seconds=seconds,
                        strategy=strategy,
                        padding=BENCHMARK_PADDING,
                        search_seconds=elapsed,
                        top_score=evidence_score(hits[0] if hits else None, method),
                        returned_count=len(hits),
                        **score_hits(hits, case, shortlist),
                        **(top_five(hits, case) if split == "library" else {}),
                        warnings="; ".join(warnings),
                        shortlist=json.dumps([passage_record(p) for p in shortlist]),
                        returned=json.dumps([passage_record(p) for p in hits]),
                    )
                )
                progress(len(records) / total, desc=f"{split}: {len(records)}/{total} queries")
    return records


def accepts(row, cutoff):
    return bool(row["returned_count"]) and (
        cutoff is None or passes_cutoff(row["top_score"], cutoff)
    )


def absence_metrics(rows, cutoff):
    absent = [row for row in rows if not row["present"]]
    positive = [row for row in rows if row["present"]]
    valid = [row for row in positive if row["hit1"]]
    absent_shown = sum(accepts(row, cutoff) for row in absent)
    valid_suppressed = sum(not accepts(row, cutoff) for row in valid)
    return dict(
        absent_shown=absent_shown,
        absent_total=len(absent),
        absent_shown_rate=absent_shown / len(absent) if absent else None,
        present_suppressed=sum(
            bool(row["returned_count"]) and not accepts(row, cutoff) for row in positive
        ),
        present_total=len(positive),
        valid_suppressed=valid_suppressed,
        valid_total=len(valid),
        valid_suppressed_rate=valid_suppressed / len(valid) if valid else None,
    )


def tune_cutoff(dev_rows):
    """Minimize equally weighted absent-match and valid-first-hit suppression rates."""
    observed = sorted({r["top_score"] for r in dev_rows if r["top_score"] is not None})
    baseline = absence_metrics(dev_rows, None)
    if not observed or not baseline["absent_total"] or not baseline["valid_total"]:
        return None
    absent_total, valid_total = baseline["absent_total"], baseline["valid_total"]

    def objective(cutoff):
        m = absence_metrics(dev_rows, cutoff)
        # Integer-weighted equivalent of the sum of the two rates.
        errors = m["absent_shown"] * valid_total + m["valid_suppressed"] * absent_total
        return errors, m["valid_suppressed"], cutoff is not None

    return min([None, *observed, math.nextafter(observed[-1], math.inf)], key=objective)


def mean_field(rows, field):
    return statistics.mean(row[field] for row in rows) if rows else None


def summarize(rows, cutoff):
    positive = [r for r in rows if r["present"]]
    with_clips = [r for r in positive if r["first_clip_seconds"] is not None]
    absent_shown = sum(bool(r["returned_count"]) for r in rows if not r["present"])
    return dict(
        **{
            key: rows[0][key]
            for key in ("split", "method", "passage_seconds", "strategy", "padding")
        },
        **(
            {key: mean_field(positive, key) for key in ("hit5", "recall5", "mrr5", "ndcg5")}
            if "hit5" in rows[0]
            else {}
        ),
        mean_search_seconds=statistics.mean(r["search_seconds"] for r in rows),
        p95_search_seconds=float(np.percentile([r["search_seconds"] for r in rows], 95)),
        positive_queries=len(positive),
        absent_queries=len(rows) - len(positive),
        candidate_hit20=mean_field(positive, "candidate_hit20"),
        hit1=mean_field(positive, "hit1"),
        hit3=mean_field(positive, "hit3"),
        mrr3=mean_field(positive, "mrr3"),
        mean_context_coverage=mean_field(positive, "context_coverage"),
        mean_first_clip_seconds=mean_field(with_clips, "first_clip_seconds"),
        positive_queries_with_clips=len(with_clips),
        median_search_seconds=statistics.median(r["search_seconds"] for r in rows),
        miss_stages={
            stage: sum(r["miss_stage"] == stage for r in positive)
            for stage in ("retrieval", "ranking", "playback", "complete")
        },
        absent_queries_returning_candidates=absent_shown,
        cutoff=cutoff,
        absence=absence_metrics(rows, cutoff),
    )


def write_report(folder, records, summaries, **metadata):
    folder.mkdir(parents=True, exist_ok=True)
    stamp = str(time.time_ns())
    csv_path = folder / f"results-{stamp}.csv"
    json_path = folder / f"summary-{stamp}.json"
    with csv_path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    json_path.write_text(
        json.dumps(
            dict(
                summaries=summaries,
                temporal_hit_rule="Overlap covers at least 25% of the shorter target or match.",
                playback_miss_rule="First result is a temporal hit but covers under 95% of the answer.",
                timing="Warm search, excluding ingestion, model loading, and clip rendering.",
                **metadata,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return summaries, str(csv_path), str(json_path)


def validate_scope(engine, cases, scope, methods):
    if not scope or any(c["recording_id"] not in scope for c in cases):
        raise ValueError("Include every labeled recording in the selected search scope.")
    if not methods or any(method not in SEARCH_METHODS for method in methods):
        raise ValueError("Choose at least one valid evaluation method.")
    if any(not engine.store.get(r)["active_index"] for r in scope):
        raise ValueError("Process every selected recording before evaluating.")
    validate_cases(cases, engine.store)


def report_metadata(cases):
    return dict(
        label_sources=sorted({str(c.get("source", "unspecified")) for c in cases}),
        reviewed_labels=sum(bool(c.get("reviewed", False)) for c in cases),
        total_labels=len(cases),
    )


def run_evaluation(engine, cases, scope, methods, progress=lambda *a, **k: None):
    validate_scope(engine, cases, scope, methods)
    records = collect_queries(
        engine, cases, scope, methods, BENCHMARK_VARIANTS[:1], "library", progress
    )
    summaries = [
        summarize([r for r in records if r["method"] == method], None) for method in methods
    ]
    return write_report(
        engine.store.root / "evaluations", records, summaries, **report_metadata(cases)
    )


def run_benchmark(engine, cases, scopes, folder, progress=lambda *a, **k: None, *, metadata=None):
    """Freeze per-configuration development cutoffs before searching held-out recordings."""
    if set(scopes) != {"development", "test"} or set(scopes["development"]) & set(scopes["test"]):
        raise ValueError("Development and test require disjoint sets of recordings.")
    if any(len(scope) < 2 or len(set(scope)) != len(scope) for scope in scopes.values()):
        raise ValueError("Each split needs at least two distinct recordings.")
    benchmark_recordings = set(scopes["development"]) | set(scopes["test"])
    if any(c["recording_id"] not in benchmark_recordings for c in cases):
        raise ValueError("Every case must belong to a benchmark recording.")
    split_cases = {
        split: [c for c in cases if c["recording_id"] in scope] for split, scope in scopes.items()
    }
    for split, scope in scopes.items():
        validate_scope(engine, split_cases[split], scope, SEARCH_METHODS)
        if {c["recording_id"] for c in split_cases[split]} != set(scope):
            raise ValueError("Each benchmark recording needs labeled queries.")
        if {c.get("present", True) for c in split_cases[split]} != {False, True}:
            raise ValueError("Each split needs both positive and absent queries.")

    def groups(rows):
        return {
            (method, seconds, strategy): [
                r
                for r in rows
                if (r["method"], r["passage_seconds"], r["strategy"]) == (method, seconds, strategy)
            ]
            for seconds, strategy in BENCHMARK_VARIANTS
            for method in SEARCH_METHODS
        }

    def collect(split):
        return collect_queries(
            engine,
            split_cases[split],
            scopes[split],
            SEARCH_METHODS,
            BENCHMARK_VARIANTS,
            split,
            progress,
        )

    dev = collect("development")
    cutoffs = {key: tune_cutoff(rows) for key, rows in groups(dev).items()}
    test = collect("test")
    summaries = []
    for split_records in (dev, test):
        for key, rows in groups(split_records).items():
            cutoff = cutoffs[key]
            summaries.append(summarize(rows, cutoff))
            for row in rows:
                row["cutoff"] = cutoff
                row["match_shown"] = accepts(row, cutoff)
    return write_report(
        Path(folder),
        dev + test,
        summaries,
        **(metadata or {}),
        scopes=scopes,
        cutoff_objective="Minimize development absent-match rate plus valid-first-hit suppression rate. "
        "Ties favor keeping valid answers and disabling the gate.",
        **report_metadata(cases),
    )


def run_saved_evaluation(engine, scope, methods, progress=lambda *a, **k: None, force=False):
    """Cache keyed by labels, retrieval settings, and active index generations."""
    if not scope:
        raise ValueError("Select recordings in the Search tab first.")
    if not methods:
        raise ValueError("Choose at least one evaluation method.")
    cases = engine.store.cases(scope)
    if not cases:
        raise ValueError(
            "No saved answer labels for these recordings. Add them in Evaluation, or import a label file once."
        )
    unprocessed = [r for r in scope if not engine.store.get(r)["active_index"]]
    if unprocessed:
        raise ValueError("Process every selected recording before evaluating.")
    fingerprint = {
        "cache_version": 3,
        "scope": sorted(scope),
        "methods": methods,
        "cases": cases,
        "indexes": [(r, engine.store.get(r)["active_index"]) for r in sorted(scope)],
        "title_model": os.getenv("TITLE_MODEL", "Qwen/Qwen2.5-0.5B-Instruct"),
        "whisper_model": os.getenv("WHISPER_MODEL", "base"),
    }
    key = hashlib.sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()
    directory = engine.store.root / "evaluations"
    directory.mkdir(exist_ok=True)
    cache = directory / f"cache-{key}.json"
    if cache.is_file() and not force:
        data = json.loads(cache.read_text())
        if Path(data["csv"]).is_file() and Path(data["summary"]).is_file():
            return data["summaries"], data["csv"], data["summary"], True
    summaries, csv_path, json_path = run_evaluation(engine, cases, scope, methods, progress)
    temporary = cache.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"summaries": summaries, "csv": csv_path, "summary": json_path})
    )
    os.replace(temporary, cache)
    return summaries, csv_path, json_path, False
