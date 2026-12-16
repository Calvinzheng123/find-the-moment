# Evaluation

Use independent answer intervals to check retrieval. Generating labels from the system's own results would not test whether those results are correct.

## Run

1. Import and process a recording.
2. Select it in Library.
3. In Evaluation, load its saved labels or enter questions and answer intervals directly.
4. Check the intervals against the original audio and mark reviewed rows.
5. Select the recordings to evaluate in Search.
6. Compare Keyword, Semantic, Hybrid, and Hybrid + reranker.
7. Download the per-query CSV and summary JSON.

Labels are saved in SQLite. An unchanged combination of labels, methods, recordings, and index generations reuses the previous report. Select Recompute for a new timing measurement. Optional automatic evaluation runs after successful transcript or chapter edits.

The MIT Lecture 01 preset is installed only for the matching original filename and full duration. Its labels come from the official captions and are initially unreviewed. The source is [MIT 6.7960, Fall 2024, Lecture 01](https://ocw.mit.edu/courses/6-7960-deep-learning-fall-2024/resources/mit6_7960f24_lec01_mp4/). Trimmed recordings may have different timestamp offsets.

## Cross-recording benchmark

The [benchmark manifest](../find_the_moment/data/mit_benchmark.json) contains 25 queries over the first eight minutes of four MIT 6.7960 recordings. It includes exact phrases, paraphrases, requests for examples, and questions whose answers are absent from both recordings in the relevant split. The 19 answer intervals were checked against the official captions and the Whisper transcripts of the corresponding audio before search. Lectures 1–2 are development, with 10 positive queries and three absent queries. Lectures 3–4 are held out, with nine positive queries and three absent queries. Each query searches both recordings in its split. [MIT OpenCourseWare lecture recordings](https://ocw.mit.edu/courses/6-7960-deep-learning-fall-2024/resources/lecture-videos/)

The runner compares all four ranking methods under three configurations. **40s Explanation** is the current default. **15s Explanation** isolates the effect of shorter transcript-aligned matches. **15s Setup and conclusion** then changes playback expansion, looking for nearby setup and conclusion cues. All configurations use three seconds of padding.

Download the four original MP4s to a local media directory. The runner checks their hashes, extracts the specified excerpts with FFmpeg, and uses the same Whisper, EmbeddingGemma 2, and reranker code as the app. It stores new reports in the output directory and keeps the indexes for repeat runs.

```bash
python -m find_the_moment.benchmark --media-dir ./mit-media --output ./benchmark-run
```

The published run includes [300 per-query results](../benchmarks/mit-6.7960/per-query.csv), [aggregate metrics and cutoffs](../benchmarks/mit-6.7960/summary.json), and [27 first-clip reviews](../benchmarks/mit-6.7960/clip-review.csv). In the per-query CSV, `shortlist` lists passages in their original retrieval order and `returned` lists the final results with their playback bounds. Filter on `split=test`, `case_id`, and `hit1` to compare methods on the same question.

### Held-out results

| Method with 40s Explanation | Candidate Hit@20 | Hit@1 | Mean answer coverage | Mean first clip |
| --- | ---: | ---: | ---: | ---: |
| Keyword | 9/9 | 6/9 | 54.6% | 55.3 s |
| Semantic | 9/9 | 7/9 | 67.1% | 54.7 s |
| Hybrid | 9/9 | 6/9 | 54.6% | 50.9 s |
| Hybrid + reranker | 9/9 | 8/9 | 68.4% | 54.6 s |

With the 40-second reranker configuration, one positive query missed at ranking and five first-ranked matches covered less than 95% of the labeled interval. For the reranker, 15s Explanation averaged 36.1% coverage and 33.2-second clips. Setup and conclusion increased those to 36.7% and 35.8 seconds. The caption-based review of actual playback intervals found standalone answers for 7/9 questions with 40s Explanation and 3/9 with each 15-second configuration. FFmpeg rendered all 27 clips, and their durations matched the reported bounds. The content review used their timed captions. These findings support keeping 40s Explanation as the default for now.

### Confidence cutoff

The runner fits one cutoff per method and passage configuration using development queries only. It minimizes the sum of the absent-match rate and the fraction of valid first hits suppressed. Ties favor retaining valid answers and leaving the cutoff disabled. It then applies those fixed cutoffs to the held-out queries. The CSV records the raw ranking and whether the cutoff would show it. The JSON includes counts and denominators.

For 40s Explanation on the held-out split:

| Method | Matches shown for absent queries, before → after | Valid first hits suppressed |
| --- | ---: | ---: |
| Keyword | 3/3 → 0/3 | 0/6 |
| Semantic | 3/3 → 1/3 | 0/7 |
| Hybrid | 3/3 → 1/3 | 0/6 |
| Hybrid + reranker | 3/3 → 0/3 | 3/8 |

To try a fitted cutoff, enter it under **Search → Advanced Settings** while using the matching search settings. A rejected query shows **No confident match**. The cutoff uses BM25 for Keyword, cosine similarity for Semantic and Hybrid, or the reranker score for Hybrid + reranker. Leave it blank to see all ranked results. The scores are method-specific, and each split has just three absent examples. Calibrate on a comparable collection before using a cutoff for other recordings.

## Library evaluation and recommendation checks

**Evaluation** runs the same saved cases and source scope for each selected method. Library runs now request five hits and use a new cache fingerprint. The published development and held-out benchmark still requests three. Previous benchmark scores below retain their original meaning.

For each present case there is one labeled interval. A match must be in the same recording and overlap at least 25% of the shorter interval. With the first valid rank r up to five, Recall@5 and HitRate@5 both equal 1, reciprocal rank is 1/r and binary NDCG@5 is 1/log₂(1+r). Later overlapping passages get no extra credit. Misses score zero. Average over positive cases. Explicit absences are excluded from these means and evaluated for returned candidates separately. Missing or invalid positive boundaries require correction. Untimed results cannot count as temporal hits. Review labels before interpreting scores. Mean, median and P95 use warmed engine searches across all cases. Inspect exported warnings for local model fallback.

Under **Recommendation evaluation**, question coverage is indexed sources with a nonempty list divided by all indexed sources, including sound-only entries. Evidence and retrieval acceptance counts candidates passing both checks divided by processed candidates. Near-duplicate rate divides duplicate rejections by those passing both checks. Diversity averages pairwise cosine distance within each list of two or more, then averages across eligible lists. Chapter coverage divides represented chapters by chapters in cached generations. Empty denominators stay blank. See [interaction metrics](event_tracking.md) for CTR and playback.

These checks diagnose the generation pipeline. Human judgments require separate review. Reusing a generated question and its own retrieval-validated passage as a final benchmark would bias results. Tune parameters on development recordings and evaluate once on independently labeled held-out material.

## Metrics

| Metric | Definition |
| --- | --- |
| Candidate Hit@20 | Fraction of positive queries with a relevant passage in the retrieval shortlist before reranking or result deduplication |
| Hit@1 | Fraction of positive queries whose first result overlaps the target |
| Hit@3 | Fraction whose first three results contain an overlapping target |
| MRR@3 | Mean reciprocal rank of the first correct result, up to rank three |
| Context coverage | Fraction of the labeled answer included in the first playback clip |
| First clip duration | Seconds in the first clip, averaged over positive queries that returned a clip |
| Median search seconds | Median warm-query retrieval time |

A retrieval hit requires overlap covering at least 25% of the shorter target or matched interval in the labeled recording. A **retrieval** miss lacks a hit in the top 20. A **ranking** miss contains a shortlist hit but misses at rank one. A **playback** miss ranks a hit first and covers under 95% of the answer interval. The independent standalone-answer review checks whether the needed information is present even when some surrounding context falls outside the clip.

Ordinary library evaluation reports how often absent queries still return candidates. The benchmark also reports the cutoff's effect on absent queries and valid first hits. Search timing excludes ingestion, transcription, initial model loading, and clip rendering.

## Initial test

A first run on one MIT lecture used eight positive queries and two absent-topic checks:

| Method | Hit@1 | Hit@3 | MRR@3 | Context coverage | Median search time |
| --- | --- | --- | --- | --- | --- |
| Keyword | 50% | 75% | 0.604 | 35.5% | 0.005 s |
| Hybrid + reranker | 87.5% | 87.5% | 0.875 | 63.4% | 0.318 s |

These values were transcribed from an initial run's UI report. They are a small caption-derived baseline, not a validated benchmark across recordings. The raw result files and hardware details have not been archived in this repo. Add those and test more recordings before making broader claims.

[evaluation-example.json](evaluation-example.json) shows the optional JSON import format. Its values are placeholders, not ground truth.
