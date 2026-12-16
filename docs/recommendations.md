# From evidence to recommendations

Read `recommendations.py` in pipeline order. The design keeps the search algorithm under evaluation out of candidate validation.

1. **Generate.** Sample up to 18 passages. Start near chapter centers, fill the largest gaps, and use evenly spaced positions when chapters are unavailable. Rotate through eight question types. The cached local title model receives numbered sentences as untrusted text and a JSON request for a question and supporting sentence number. The server copies that sentence from the passage. A model that supplies the full sentence instead of its number must match the source sentence exactly. A lightweight pattern matcher also proposes questions about explicit subjects. It can operate without Qwen. Both paths still need the embedding model.
2. **Validate.** Check passage membership, exact evidence, quoted phrases, numbers, question length, format and shared content words. Reject vague prompts. A fixed Hybrid search over this source must recover the passage within five results. This measures retrievability. A plausible question can still contain a false premise or rely on a transcription error. Review the original excerpt before using it as a label.
3. **Filter and score.** Compare normalized question vectors and token sets. Prefer generated questions over templates repeating their subjects. Reject identical evidence and near duplicates above 0.95 cosine or at least 0.8 token Jaccard. For rank r, shared term count t and evidence length c in characters, use
   `0.55/r + 0.25 min(1,t/6) + 0.20 min(1,c/100)`.
   This hand-tuned score rewards recoverability, specificity and context. Long quotations can receive too much credit. Test these weights against independently reviewed questions.
4. **Diversify.** For question q and selected set S, maximize
   `λ relevance(q) − (1 − λ) max cosine(q,s) for s in S`.
   Redundancy starts at zero. Normalize vectors with a small norm floor and clip similarity and relevance to [0,1]. Break ties by unseen chapter, unseen category and original order. Stop at five or exhaustion. Set FTM_MMR_WEIGHT between 0 and 1, then regenerate.
5. **Serve.** A single worker accepts up to 20 outstanding jobs, coalescing repeated requests for the same index. Write only if the active index still matches. Store the selected vectors, question, category, evidence, zero-based passage ID within that generation, recording ID, times, model, version, score, rank and rejection counts. Index changes invalidate old recommendations. Regenerate after changing model settings. Jobs are in memory and can be retried after a restart.

## Worked MMR example

With λ = 0.7 the first pick has the highest relevance. Suppose a second definition has relevance 0.90 and similarity 0.95 to that pick. It scores 0.630 − 0.285 = **0.345**. A procedure with relevance 0.80 and similarity 0.10 scores 0.560 − 0.030 = **0.530**. Pick the procedure. Increasing λ favors the strongest individual items.

## Related questions

Retrieve cached questions for sources represented in the hits. Exclude the current query and up to 25 recent session queries. Combine 55% query cosine, 25% cached quality and 20% reciprocal within-source rank of the best evidence or chapter match. Deduplicate and run MMR for three choices. Clicking runs a fresh speech search with the selected ranking. No evidence passage is pinned. Clear session history to reset exclusions.

For a small study, compare λ = 1 with 0.7 on the same transcripts. Blindly rate answerability and usefulness, record repeated topics, and inspect rejected candidates. Hold out different recordings for the final comparison. A higher cosine distance alone can reward irrelevant questions.
