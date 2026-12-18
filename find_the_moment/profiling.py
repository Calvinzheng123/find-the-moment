"""Request-local, exclusive stage timers. No query or media content in exported fields."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from time import perf_counter

STAGES = {
    "model_init": "Model initialization",
    "query_embedding": "Query embedding",
    "sqlite": "SQLite reads",
    "passage_loading": "Passage embeddings",
    "bm25": "BM25",
    "semantic": "Semantic scoring",
    "rrf": "Rank fusion",
    "rerank_compute": "Reranking",
    "clip": "Clip preparation",
    "followups": "Follow-ups",
}


@dataclass
class Profile:
    times: dict = field(default_factory=dict)
    stack: list = field(default_factory=list)
    indexes: dict = field(default_factory=dict)
    query_vector: object = None
    query_hit: bool = False
    clip_hit: bool = False

    def fields(self):
        return {
            **{key + "_ms": v * 1000 for key, v in self.times.items()},
            "temperature": "cold" if "model_init" in self.times else "warm",
            "query_cache_hit": self.query_hit,
            "clip_cache_hit": self.clip_hit,
        }


current = ContextVar("search_profile", default=None)


def profiled(fn):
    @wraps(fn)
    def call(*args, **kwargs):
        token = current.set(Profile())
        try:
            return fn(*args, **kwargs)
        finally:
            current.reset(token)

    return call


@contextmanager
def measure(name):
    profile = current.get()
    if profile is None:
        yield
        return
    profile.stack.append(0.0)
    start = perf_counter()
    try:
        yield
    finally:
        elapsed = perf_counter() - start
        exclusive = elapsed - profile.stack.pop()
        profile.times[name] = profile.times.get(name, 0) + exclusive
        if profile.stack:
            profile.stack[-1] += elapsed
