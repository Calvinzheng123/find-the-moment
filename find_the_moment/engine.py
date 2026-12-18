"""Persistent media processing, retrieval, correction, and collection search."""

import logging
import math
import os
import threading
import time
from collections import OrderedDict
from hashlib import sha256

import numpy as np

from .core import (
    PASSAGE_SECONDS,
    SEARCH_METHODS,
    SHORT_PASSAGE_SECONDS,
    chapter_for,
    context_range,
    diverse,
    edit_chapter,
    evidence_score,
    group_segments,
    merge_chapters,
    passes_cutoff,
    retrieve,
    split_chapter,
    split_topics,
    validate_segments,
)
from .models import Models
from .profiling import current, measure
from .storage import Store

LOCK = threading.RLock()


class Engine:
    def __init__(self, store=None, models=None):
        self.store = store or Store()
        self.models = models or Models()
        self.transcription_lock = threading.Lock()
        self._queries = OrderedDict()

    def _query(self, query, indexes):
        # UI-only cache. Offline evaluation continues to encode every query.
        trace = current.get()
        if trace is None:
            return self.models.encode(query, "SearchQuery")
        scope = tuple(
            (rid, i["recording"]["active_index"], i["recording"]["title"])
            for rid, i in indexes.items()
        )
        key = (os.getenv("FTM_EMBEDDING_REVISION"), scope, sha256(query.encode()).digest())
        if key in self._queries:
            self._queries.move_to_end(key)
            trace.query_hit = True
        else:
            self._queries[key] = self.models.encode(query, "SearchQuery")
            if len(self._queries) > 64:
                self._queries.popitem(last=False)
        trace.query_vector = self._queries[key]
        return trace.query_vector

    def build_index(self, recording_id, segments, generated, progress):
        self.store.get(recording_id)
        progress(0.56, desc="Segmenting transcript")
        if segments and segments[0]["start"] is None:
            progress(0.6, desc="Generating embeddings")
            return segments, [], self.models.encode([s["text"] for s in segments], "Document"), []
        passages = group_segments(segments)
        progress(0.6, desc="Generating embeddings")
        units = group_segments(segments, 30, False)
        vectors = (
            self.models.encode([p["text"] for p in passages], "Document")
            if passages
            else np.empty((0, 768), np.float32)
        )
        unit_vectors = (
            self.models.encode([u["text"] for u in units], "Document")
            if units
            else np.empty((0, 768), np.float32)
        )
        chapters = split_topics(units, unit_vectors)
        progress(0.7, desc="Classifying sections and passages…")
        for p, label in zip(passages, self.models.classify([p["text"] for p in passages])):
            p.update(label)
        for c, label in zip(
            chapters,
            self.models.classify(
                [
                    " ".join(
                        s["text"]
                        for s in segments
                        if s["start"] < c["end"] and s["end"] > c["start"]
                    )
                    for c in chapters
                ]
            ),
        ):
            c.update(label)
        warnings = []
        if generated:
            for i, c in enumerate(chapters):
                text = " ".join(
                    s["text"] for s in segments if s["start"] < c["end"] and s["end"] > c["start"]
                )
                progress(
                    0.75 + 0.2 * (i + 1) / max(1, len(chapters)),
                    desc=f"Writing title {i + 1}/{len(chapters)}…",
                )
                try:
                    c.update(self.models.describe(text))
                except Exception as exc:
                    logging.warning("Metadata fallback: %s", type(exc).__name__)
                    warnings.append(
                        f"Section {i + 1}: used transcript-based title because generation failed."
                    )
        return passages, chapters, vectors, warnings

    def import_recording(self, upload, url, generated, progress):
        from .media import prepare_source, source_key

        source_key(upload, url)
        started = time.perf_counter()
        prepared = prepare_source(upload, url, progress)
        with LOCK:
            recording_id, reused = self.store.ingest(prepared)
        acquisition = time.perf_counter() - started
        existing = self.store.load_index(recording_id)
        if existing:
            return recording_id, "Reused saved media, transcript, chapters, and embeddings."
        return recording_id, self.process(recording_id, generated, progress, acquisition)

    def process(self, recording_id, generated, progress, acquisition=0):
        recording = self.store.get(recording_id)
        started = time.perf_counter()
        with self.transcription_lock:
            if not recording["wav"]:
                raise ValueError("Transcript only. Use transcript corrections.")
            segments = self.models.transcribe(recording["wav"], progress, recording["duration"])
        with LOCK:
            transcription = time.perf_counter() - started
            passages, chapters, vectors, warnings = self.build_index(
                recording_id, segments, generated, progress
            )
            progress(0.96, desc="Building search index")
            self.store.save_index(
                recording_id,
                segments,
                passages,
                chapters,
                vectors,
                {
                    "acquisition_seconds": acquisition,
                    "transcription_seconds": transcription,
                    "indexing_seconds": time.perf_counter() - started - transcription,
                    "processing_seconds": time.perf_counter() - started + acquisition,
                },
            )
        progress(1, desc="Saved recording and indexes.")
        return f"Saved {len(segments)} transcript segments and {len(chapters)} chapters. " + (
            " ".join(warnings) if warnings else ""
        )

    def correct_transcript(self, recording_id, rows, generated, progress):
        recording = self.store.get(recording_id)
        if not recording["media"] and not recording["duration"]:
            segments = [
                dict(start=None, end=None, text=str(row[2]).strip()) for row in rows if row[2]
            ]
            if not segments:
                raise ValueError("Enter transcript text.")
        else:
            segments = validate_segments(rows, recording["duration"])
        started = time.perf_counter()
        with LOCK:
            passages, chapters, vectors, warnings = self.build_index(
                recording_id, segments, generated, progress
            )
            self.store.save_index(
                recording_id,
                segments,
                passages,
                chapters,
                vectors,
                {"last_reindex_seconds": time.perf_counter() - started},
            )
        return (
            "Corrections saved and passages reindexed. Chapters were rebuilt; prior chapter edits are retained in the previous index generation. "
            + " ".join(warnings)
        )

    def sounds(self, recording_id, seconds, progress):
        cached = self.store.load_sounds(recording_id, seconds)
        if cached is not None:
            return cached
        import soundfile as sf

        recording = self.store.get(recording_id)
        spans = []
        batches = []
        with LOCK, sf.SoundFile(recording["wav"]) as audio:
            width = int(seconds * 16000)
            hop = max(1, width // 2)
            start = 0
            while start < len(audio):
                end = min(start + width, len(audio))
                spans.append({"start": start / 16000, "end": end / 16000, "text": ""})
                if end == len(audio):
                    break
                start += hop
            for offset in range(0, len(spans), 2):
                inputs = []
                for p in spans[offset : offset + 2]:
                    a, b = round(p["start"] * 16000), round(p["end"] * 16000)
                    audio.seek(a)
                    inputs.append({"audio": audio.read(b - a, dtype="float32")})
                batches.append(self.models.encode(inputs))
                progress(
                    0.1 + 0.8 * (offset + len(inputs)) / len(spans),
                    desc=f"Indexing sounds: {offset + len(inputs)}/{len(spans)}",
                )
        vectors = np.concatenate(batches)
        self.store.save_sounds(recording_id, seconds, spans, vectors)
        return spans, vectors

    def speech_passages(self, index, seconds, progress):
        standard = seconds == PASSAGE_SECONDS or not index["recording"]["duration"]
        revision = os.getenv("FTM_EMBEDDING_REVISION", "")
        # Older primary indexes predate revision metadata. Keep them readable.
        if standard and index.get("embedding_revision", revision) == revision:
            return index["passages"], index["vectors"]
        cached = self.store.load_passage_variant(index, seconds)
        if cached is not None:
            return cached
        passages = (
            [dict(p) for p in index["passages"]]
            if standard
            else group_segments(index["segments"], seconds)
        )
        vectors = index["vectors"][:0]
        if passages:
            progress(0.2, desc=f"Indexing passages for {index['recording']['title']}…")
            texts = [p["text"] for p in passages]
            vectors = self.models.encode(texts, "Document")
            for passage, label in zip(passages, self.models.classify(texts)):
                passage.update(label)
        self.store.save_passage_variant(index, seconds, passages, vectors)
        return passages, vectors

    def search(
        self,
        query,
        recording_ids,
        mode="Spoken content",
        method="Hybrid + reranker",
        seconds=6,
        count=5,
        strategy="Explanation",
        padding=3,
        progress=lambda *a, **k: None,
        *,
        passage_seconds=PASSAGE_SECONDS,
        shortlist=None,
        timing=None,
        cutoff=None,
    ):
        if not query or not query.strip():
            raise ValueError("Enter a search question or sound description.")
        if not recording_ids:
            raise ValueError("Select at least one processed recording.")
        if mode not in {"Spoken content", "Sounds", "Both"}:
            raise ValueError("Invalid search mode.")
        if method not in SEARCH_METHODS:
            raise ValueError("Invalid speech ranking method.")
        if passage_seconds not in (PASSAGE_SECONDS, SHORT_PASSAGE_SECONDS):
            raise ValueError("Choose standard or short transcript passages.")
        if cutoff is not None and (mode != "Spoken content" or not math.isfinite(cutoff)):
            raise ValueError("Enter a finite confidence cutoff for Spoken content mode.")
        if count < 1 or count > 20:
            raise ValueError("Result count must be between 1 and 20.")
        started = time.perf_counter()
        speech_items = []
        speech_vectors = []
        all_sounds = []
        indexes = {}
        warnings = []
        with LOCK:
            for rid in recording_ids:
                index = self.store.load_index(rid)
                if index is None:
                    warnings.append(
                        f"{self.store.get(rid)['title']}: no transcript index; process it first."
                    )
                    continue
                indexes[rid] = index
            if current.get() is not None:
                current.get().indexes = indexes
            if method == "Keyword" and mode == "Spoken content":
                q = np.zeros(768, dtype=np.float32)
            else:
                with measure("query_embedding"):
                    q = self._query(query, indexes)
            for rid, index in indexes.items():
                recording = index["recording"]
                if mode in {"Spoken content", "Both"}:
                    passages, vectors = self.speech_passages(index, passage_seconds, progress)
                    if current.get() is not None:
                        # Related questions use exactly the passage variant just ranked.
                        index.update(passages=passages, vectors=vectors)
                    for p in passages:
                        chapter = chapter_for(p["start"], p["end"], index["chapters"])
                        speech_items.append(
                            dict(
                                p,
                                recording_id=rid,
                                title=recording["title"],
                                mode="Speech",
                                chapter_id=chapter["id"] if chapter else None,
                                chapter_title=chapter["title"] if chapter else "",
                                section_type=chapter["section_type"]
                                if chapter and chapter.get("reviewed")
                                else p.get("section_type", "Discussion"),
                            )
                        )
                    speech_vectors.append(vectors)
                if mode in {"Sounds", "Both"} and recording["media"]:
                    spans, vectors = self.sounds(rid, int(seconds), progress)
                    ranked = retrieve(
                        query,
                        [
                            dict(
                                p,
                                recording_id=rid,
                                title=recording["title"],
                                mode="Sound",
                                section_type="Sound",
                            )
                            for p in spans
                        ],
                        vectors,
                        q,
                        "Semantic",
                        20,
                    )
                    all_sounds += ranked
            speech = []
            if speech_items:
                corpus = (
                    speech_vectors[0]
                    if len(speech_vectors) == 1
                    else np.concatenate(speech_vectors)
                )
                speech = retrieve(query, speech_items, corpus, q, method, 20)
                if timing is not None:
                    timing["Retrieval"] = time.perf_counter() - started
                if shortlist is not None:
                    shortlist.extend(dict(p) for p in speech)
                if method == "Hybrid + reranker":
                    progress(0.9, desc="Reranking candidate passages…")
                    try:
                        before = time.perf_counter()
                        with measure("rerank_compute"):
                            values = self.models.rerank(query, speech)
                        if timing is not None:
                            timing["Reranking"] = time.perf_counter() - before
                        for p, value in zip(speech, values):
                            p["rerank_score"] = float(value)
                        # Preserve a small explicit section-intent signal after reranking.
                        from .core import intent

                        target = intent(query)
                        speech.sort(
                            key=lambda p: (
                                p["rerank_score"]
                                + (0.4 if target and p["section_type"] == target else 0)
                            ),
                            reverse=True,
                        )
                    except Exception:
                        logging.exception("Reranker unavailable")
                        warnings.append("Reranker unavailable; returned hybrid retrieval results.")
            all_sounds.sort(key=lambda p: p["similarity"], reverse=True)
            if mode == "Both":
                combined = []
                for i in range(max(len(speech), len(all_sounds))):
                    if i < len(speech):
                        combined.append(speech[i])
                    if i < len(all_sounds):
                        combined.append(all_sounds[i])
            else:
                combined = speech if mode == "Spoken content" else all_sounds
            selected = diverse(combined, int(count))
        if cutoff is not None and not passes_cutoff(
            evidence_score(selected[0] if selected else None, method), cutoff
        ):
            selected = []
            warnings.append("No confident match.")
        for p in selected:
            index = indexes[p["recording_id"]]
            r = index["recording"]
            p["offset"] = r["offset"] or 0
            if p["start"] is None:
                p.update(play_start=None, play_end=None, video_id=None)
                continue
            p["play_start"], p["play_end"] = context_range(
                p,
                index["segments"],
                index["chapters"],
                r["duration"],
                strategy if p["mode"] == "Speech" else "Matched passage",
                padding,
            )
            p["video_id"] = r["video_id"]
        elapsed = time.perf_counter() - started
        progress(1, desc="Search complete.")
        return selected, elapsed, warnings

    def edit(self, recording_id, chapter_id, title, label, start, end):
        with LOCK:
            index = self.store.load_index(recording_id)
            chapters = edit_chapter(
                index["chapters"],
                chapter_id,
                title,
                label,
                start,
                end,
                index["recording"]["duration"],
            )
            self.store.save_chapters(recording_id, chapters)

    def split(self, recording_id, chapter_id, point):
        with LOCK:
            index = self.store.load_index(recording_id)
            chapters = split_chapter(
                index["chapters"],
                chapter_id,
                point,
                index["segments"],
                index["recording"]["duration"],
            )
            self.store.save_chapters(recording_id, chapters)

    def merge(self, recording_id, chapter_id):
        with LOCK:
            index = self.store.load_index(recording_id)
            chapters = merge_chapters(index["chapters"], chapter_id, index["recording"]["duration"])
            self.store.save_chapters(recording_id, chapters)
