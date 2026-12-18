"""Local-only interaction records. Accept only explicitly named non-content fields."""

import json
import logging
import os
import uuid
from datetime import UTC, datetime

from .profiling import STAGES

FIELDS = (
    {key + "_ms" for key in STAGES}
    | {"temperature", "query_cache_hit", "clip_cache_hit", "strong_match"}
    | set(
        "session_id pseudonymous_user_id search_id recording_id result_id result_rank requested_ranking_method effective_ranking_method confidence_variant resolution_source query_source latency_ms result_count feedback_type suggestion_id impression_id scope retrieval_ms reranking_ms traffic_type".split()
    )
)


def session():
    traffic = os.getenv("FTM_TRAFFIC_TYPE", "local")
    return dict(
        session_id=str(uuid.uuid4()),
        pseudonymous_user_id=str(uuid.uuid4()),
        traffic_type=traffic
        if traffic in {"local", "synthetic", "targeted", "experiment"}
        else "local",
    )


def record(store, name, context, **fields):
    try:
        data = {k: v for k, v in {**context, **fields}.items() if k in FIELDS}
        data.update(
            event_id=str(uuid.uuid4()),
            event_name=name,
            timestamp_utc=datetime.now(UTC).isoformat(),
            event_schema_version=1,
        )
        with store.connect() as db:
            db.execute("PRAGMA busy_timeout=200")
            db.execute("INSERT INTO events VALUES(?,?)", (data["event_id"], json.dumps(data)))
        return True
    except Exception:
        logging.getLogger(__name__).warning("Local event write failed")
        return False


def read(store):
    with store.connect() as db:
        return [
            json.loads(row[0]) for row in db.execute("SELECT payload FROM events ORDER BY rowid")
        ]


def clear(store, confirmed):
    if not confirmed:
        return "Confirm deletion before clearing local events."
    with store.connect() as db:
        db.execute("DELETE FROM events")
    return "Local event history cleared."


def export(store):
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(read(store), f, indent=2)
        return f.name


def impressions(store, items, previous, identity, scope):
    def signature(rows):
        return [(q["recording_id"], q["question"]) for q in rows]

    if signature(items) == signature(previous):
        return [dict(q, impression_id=p.get("impression_id")) for q, p in zip(items, previous)]
    if not items:
        return []
    key = str(uuid.uuid4())
    record(
        store,
        "suggestions_displayed",
        identity,
        impression_id=key,
        scope=scope,
        result_count=len(items),
    )
    return [dict(q, impression_id=key) for q in items]


def played(store, context):
    if context and context.get("result_id"):
        record(store, "clip_played", context)
