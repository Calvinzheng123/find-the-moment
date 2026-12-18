"""Opt-in calibration tied to the searched scope, index generations and model revision."""

import hashlib
import json
import os
from pathlib import Path

from .core import PASSAGE_SECONDS, SEARCH_METHODS, evidence_score
from .evaluation import absence_metrics, temporal_hit, tune_cutoff
from .profiling import profiled


def signature(indexes, seconds):
    return (
        tuple((rid, i["recording"]["active_index"]) for rid, i in indexes.items()),
        seconds,
        os.getenv("FTM_EMBEDDING_REVISION"),
    )


def labels(index, split):
    rid = index["recording"]["id"]
    examples = json.loads((Path(__file__).parent / "data/search_labels.json").read_text()).get(
        rid, {}
    )
    fingerprint = hashlib.sha256(str([p["text"] for p in index["passages"]]).encode()).hexdigest()
    if examples.get("passages") != fingerprint:
        return []
    return [
        dict(
            query=q,
            recording_id=rid,
            present=bool(bounds),
            **(dict(expected_start=bounds[0], expected_end=bounds[1]) if bounds else {}),
        )
        for q, *bounds in examples[split]
    ]


@profiled
def score(engine, ids, seconds, case, method):
    hits, _, warnings = engine.search(case["query"], ids, method=method, passage_seconds=seconds)
    if warnings:
        raise ValueError("Calibration requires available models and indexed recordings.")
    first = hits[0] if hits else None
    return dict(
        present=case["present"],
        returned_count=len(hits),
        hit1=bool(first and case["present"] and temporal_hit(first, case)),
        top_score=evidence_score(first, method),
    )


def fit(engine, ids, seconds, *, demo=False):
    if not ids or len(ids) != 1:
        raise ValueError("Select one indexed recording to calibrate.")
    index = engine.store.load_index(ids[0])
    if not index:
        raise ValueError("Index the selected recording first.")
    reviewed = [c for c in engine.store.cases(ids) if c["reviewed"]] if not demo else []
    cases = reviewed or labels(index, "dev")
    if {c["present"] for c in cases} != {False, True}:
        raise ValueError("Add reviewed present and absent queries in Insights first.")
    thresholds = {}
    report = {}
    for method in SEARCH_METHODS:
        rows = [score(engine, ids, seconds, c, method) for c in cases]
        value = tune_cutoff(rows)
        thresholds[method] = value
        report[method] = dict(cutoff=value, dev=absence_metrics(rows, value))
        if demo:
            test = [score(engine, ids, seconds, c, method) for c in labels(index, "test")]
            report[method].update(
                baseline=absence_metrics(test, None), test=absence_metrics(test, value), scores=test
            )
    return dict(
        signature=signature({ids[0]: index}, seconds), thresholds=thresholds, count=len(cases)
    ), report


if __name__ == "__main__":
    from .engine import Engine

    engine = Engine()
    results = {}
    for row in engine.store.list():
        if row["active_index"] and labels(engine.store.load_index(row["id"]), "dev"):
            _, results[row["id"]] = fit(engine, [row["id"]], PASSAGE_SECONDS, demo=True)
    print(json.dumps(results, indent=2))


def threshold(calibration, indexes, seconds, method):
    if calibration and calibration["signature"] == signature(indexes, seconds):
        return calibration["thresholds"].get(method)
    return None
