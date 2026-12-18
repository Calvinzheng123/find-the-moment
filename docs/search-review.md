# Search performance and quality review

## What was measured

The local replay used an Apple Silicon Mac, the existing Python 3.12 environment, cached model weights, CPU inference, the first 310 seconds of MIT 6.7960 and 45 seconds of NASA episode 447. Four fixed queries in `search_benchmark.py` cover two MIT topics, a NASA podcast listing and an unsupported oxygen question. Each search used one recording, Spoken content, Hybrid + reranker, five results, standard passages, Explanation and three seconds of padding. Suggestions were on and rejection was off. Manual ranking removes Confidence network variation. Live Auto latency can differ.

Each of three fresh processes per version ran the first MIT query once, then the four-query sequence five times. Version order was baseline first, optimized first, baseline first. The baseline had the same timers and callback boundary before caching and follow-up changes. Each process used a disposable database and media copy. Cold includes lazy model initialization after importing the app. The OS file cache was not flushed. New and Repeat partition warm searches by whether that query had already run in this process. New includes two audio queries and one video query per trial. The two subsets have different media mixes.

Times are milliseconds, shown as median / P95 using NumPy linear percentiles. Counts give before / after. Total measures the entire Python search callback including preview, follow-ups and event writing. Insights measures through follow-ups just before completion logging. Neither includes browser rendering, queue time or media transfer. Individual stage timers exclude nested measurements. Other Python work fills the remainder. Percentiles cannot be added.

| Phase and timer | Samples | Before | After |
| --- | ---: | ---: | ---: |
| Cold total_ms | 3 / 3 | 5269.855 / 6983.017 | 4842.988 / 5254.726 |
| Cold model_init_ms | 3 / 3 | 4458.763 / 6062.455 | 4170.561 / 4562.335 |
| Cold query_embedding_ms | 3 / 3 | 217.188 / 252.904 | 127.827 / 128.600 |
| Cold sqlite_ms | 3 / 3 | 3.745 / 3.751 | 1.634 / 2.862 |
| Cold passage_loading_ms | 3 / 3 | 0.281 / 0.326 | 0.131 / 0.133 |
| Cold semantic_ms | 3 / 3 | 0.025 / 0.026 | 0.021 / 0.033 |
| Cold bm25_ms | 3 / 3 | 0.244 / 0.252 | 0.277 / 0.283 |
| Cold rrf_ms | 3 / 3 | 0.150 / 0.159 | 0.157 / 0.160 |
| Cold rerank_compute_ms | 3 / 3 | 62.045 / 136.377 | 55.526 / 57.702 |
| Cold clip_ms | 3 / 3 | 513.529 / 558.607 | 505.017 / 541.732 |
| Cold followups_ms | 3 / 3 | 0.217 / 0.252 | 0.764 / 0.794 |
| Warm total_ms | 60 / 60 | 347.044 / 704.888 | 66.032 / 104.648 |
| Warm query_embedding_ms | 60 / 60 | 67.184 / 122.423 | 0.009 / 52.123 |
| Warm sqlite_ms | 60 / 60 | 1.821 / 2.339 | 0.867 / 0.958 |
| Warm passage_loading_ms | 60 / 60 | 0.261 / 0.356 | 0.121 / 1.044 |
| Warm semantic_ms | 60 / 60 | 0.016 / 0.021 | 0.015 / 0.023 |
| Warm bm25_ms | 60 / 60 | 0.134 / 0.239 | 0.140 / 0.242 |
| Warm rrf_ms | 60 / 60 | 0.014 / 0.019 | 0.012 / 0.016 |
| Warm rerank_compute_ms | 60 / 60 | 35.774 / 64.298 | 34.486 / 61.111 |
| Warm clip_ms | 60 / 60 | 240.274 / 515.012 | 4.923 / 29.675 |
| Warm followups_ms | 60 / 60 | 0.088 / 0.203 | 0.205 / 0.691 |
| New total_ms | 9 / 9 | 70.727 / 666.356 | 78.422 / 612.130 |
| Repeat total_ms | 51 / 51 | 611.040 / 705.440 | 64.119 / 70.519 |

The warm median fell 81% on this repeat-heavy workload. The median for first-seen warm queries increased by 7.7 ms. Cold model initialization still dominates and three cold starts provide little information about tail behavior. An earlier single 12-warm-search pilot even showed a P95 regression from 642 to 879 ms with an expensive video miss. The original 4356 ms historical median mixes different searches without temperature labels and cannot serve as a paired control.

All 63 paired searches returned the same ordered intervals and reranker scores within an absolute tolerance of 0.000001. This checks ranking parity on these recordings. It does not establish relevance on unseen content.

## Why the timings changed

- A request-local profile shares loaded indexes between retrieval, preview and follow-ups. Closing the request releases the references, including on exceptions. Event fields contain durations and cache indicators, never query text or vectors. A cold event means this request initialized a model. A warm event can still miss both caches.
- A bounded least-recently-used map holds 64 query vectors per engine, scoped by exact query, recording IDs and titles, active index generations and configured encoder revision. Reuse the vector for follow-ups. Ordinary offline ranking evaluations continue to encode independently. A new generation follows transcript edits, chapter edits and reindexing.
- The video cache retains 32 file references keyed by input file metadata, generation, title, model revision, interval and output folder. A missing preview is rendered again. Gradio still owns temporary file cleanup. Audio is inexpensive to slice directly. Earlier profiling showed roughly 459 ms to prepare a video clip, while SQLite reads took under 2 ms at the warm median. BM25 corpus reconstruction, matrix scoring, fusion and loading NumPy vectors were sub-millisecond here. They remain request-local to avoid keeping large or stale indexes in memory.
- Pin the same encoder revision for indexing and search. Newly written indexes record it. A changed revision reloads model and label vectors, invalidates derived sound and passage caches and builds compatible passage vectors on demand. Existing primary indexes and recommendations without provenance remain readable. Reindex those and refresh questions when changing models. An unpinned upstream model change cannot be detected from the environment.
- A separate PyTorch 2.8 probe with ten warm iterations per device used the first MIT query and nine passages. CPU vs Metal median / P95 was 36.1 / 44.8 vs 41.5 / 62.2 ms for encoding and 55.5 / 63.3 vs 33.4 / 39.4 ms for reranking. Maximum absolute differences were about 0.000000097 and 0.00000644 respectively. Metal reranking merits larger trials. Device defaults remain unchanged.

## Optional weak-match rejection

Select one source on Home. In **Settings → Relevance filter · experimental**, choose **Calibrate for selected recording**, then **Hide weak matches when calibrated**. Leave the Developer cutoff blank. For your own recordings, first save reviewed positive queries with answer intervals and reviewed absence queries in **Insights → Offline retrieval evaluation** with Developer mode enabled. Include difficult negatives with similar vocabulary. Reserve other queries for testing. Refit after label changes.

The session uses reviewed cases or, when none exist, development examples for an exact known passage fingerprint from `data/search_labels.json`. Each method fits separately by minimizing the sum of absent-query display rate and valid-first-hit suppression rate. Ties favor preserving correct hits and then leaving rejection off. Keyword uses BM25. Semantic and Hybrid use the cosine score of their respective winners because reciprocal rank fusion measures rank agreement, which can be high even when all candidates are weak. The reranker uses its own score. None are calibrated probabilities. The effective method after any Confidence resolution or reranker fallback determines which threshold applies. A change in scope, generation, passage size or encoder revision disables a stale fit. Sound and mixed searches bypass it. Explicit Developer cutoffs retain their original behavior.

Each excerpt had four positive and four negative fit cases plus two positive and two negative held-out queries. The test queries share recordings with the fit queries. A valid first hit meets the existing temporal overlap criterion. These small same-source checks are exploratory.

| Method | NASA fit | MIT fit | Absent shown before → after | Valid first hits hidden |
| --- | ---: | ---: | ---: | ---: |
| Keyword | 0.81138 | 3.87783 | 2/4 → 0/4 | 0/3 |
| Semantic | 0.68862 | 0.69760 | 4/4 → 0/4 | 0/4 |
| Hybrid | 0.68862 | 0.69760 | 4/4 → 0/4 | 0/4 |
| Hybrid + reranker | −3.88734 | −2.14243 | 4/4 → 0/4 | 1/4 |

The short NASA intro contains subscription prompts and the episode announcement. It does not explain oxygen in spaceflight. Relative ranking previously surfaced the nearest passage. The reranker scored it around −10.84. The experimental filter hid it, but also suppressed a valid MIT group-size answer. This is why rejection is opt-in. **View nearest matches** reveals the same results without reranking. **Import a longer excerpt** opens the import dialog for supported links. Reuse the original URL for podcasts because links are not retained. A longer excerpt still might lack an answer.

## Recommendation diagnostics

These measurements describe the cached generation pipeline. Serving changes do not regenerate questions or improve these figures automatically.

| Metric | Observed | Definition |
| --- | ---: | --- |
| Question coverage | 1/2 = 50% | Indexed recordings with at least one question divided by indexed recordings |
| Evidence and retrieval acceptance | 5/14 = 35.71% | Three accepted plus two duplicate rejections divided by accepted plus all recorded rejections |
| Near-duplicate rate | 2/5 = 40% | Duplicate rejections divided by candidates that passed evidence and retrieval, including duplicate evidence and lexical or semantic matches |
| Intra-list cosine distance | 0.3644 | Mean of one minus cosine similarity across three unordered pairs in one eligible list, averaged equally across eligible lists |
| Chapter coverage | 1/3 = 33.33% | Distinct represented chapters per recording summed over cached chapter counts |

Previously any question from a matched recording could enter the pool. Follow-ups now require direct evidence in the selected passage or a content term shared by query, passage, evidence and question. Prior questions are excluded. The score averages query and passage similarity, the cached quality score (source recovery rank, specificity and evidence length) and direct support. Maximal marginal relevance then penalizes redundancy. The weights are heuristics. Word overlap can miss paraphrases or admit broad terms.

In the two MIT replay queries, the deep-learning follow-up list shrank from two to one, dropping the grading question. The final-project query went from two unrelated questions to zero. Only MIT had cached suggestions. Cross-source balancing was verified with fixtures. Home prioritizes the least represented eligible source, checks duplicates and displays the source name. There is no measured CTR lift.

## Reproduce

Run from the repository root with cached models and FFmpeg. Use the pinned revision below only with matching indexes. The local review bundle includes the instrumented baseline source, six measured JSON runs, calibration results and screenshots. It excludes media, databases, credentials and model files. Set REVIEW to its extracted directory. The two-source run needs the matching MIT and NASA excerpts. Use the same library for both versions. For the MIT demo alone, add `--mit-only` to both benchmark commands. That smaller workload has different timings.

```bash
export HF_HUB_OFFLINE=1 GRADIO_ANALYTICS_ENABLED=False
export FTM_EMBEDDING_REVISION=914f7f89142e33e77833254d9c9b90c3cef7303b
export MEDIA_LIBRARY_DIR="$PWD/recording_library"
REVIEW=/private/tmp/ftm-search-review
PY="$PWD/.venv/bin/python"
OUT=$(mktemp -d)
(cd "$REVIEW/baseline" && "$PY" -m find_the_moment.search_benchmark --rounds 5 --output "$OUT/before.json")
"$PY" -m find_the_moment.search_benchmark --rounds 5 --output "$OUT/after.json" --compare "$OUT/before.json"
"$PY" -m find_the_moment.relevance
"$PY" -m unittest discover -s tests
```

The relevance command reports only matching labeled excerpts. Repeat benchmarks in fresh processes and alternate order to reduce systematic warm-up bias. Keep the raw files for stage percentiles. Browser screenshots show activity in a disposable library including manual checks. Dashboard conversion values are illustrative local activity.
