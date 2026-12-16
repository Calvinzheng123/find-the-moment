# Recommendation diagnostics

## What failed on MIT

The original 5:10 MIT index had nine passages. **All nine Qwen proposals failed before retrieval.** The old code reduced three parsing failures to empty dictionaries, then reported them as evidence failures. Two outputs contained malformed JSON and one contained no JSON object. All six parsed responses pointed to the first sentence, matching the example number in the prompt. The code copied that sentence correctly. Five questions shared fewer than two useful terms with it and one failed the remaining support checks.

For example, passage 2 starts by asking about deep learning. Qwen asked about differential programming but cited sentence 1. A later sentence in the same passage mentions that concept. Even an exact word match to the later sentence would not establish that it supplies a definition. The diagnostic runner checks other sentences for analysis only. It never substitutes a more convenient citation.

## Method

I compared the same saved passages and embeddings using Qwen2.5-0.5B-Instruct on CPU with greedy decoding, the same fixed Hybrid top-five check and the same MMR settings. The application library contained the MIT lecture excerpt. Three additional indexed sources came from isolated smoke-test libraries. The 48-second lecture overlaps the MIT recording. The other sources were an original untimed City gardens transcript and a 35-second NASA podcast introduction. The comparison contains 15 passages per strategy. It is a small development sample with overlapping material.

| Strategy | Context | Output and checks |
| --- | --- | --- |
| Original, numbered | Whole passage with sentence numbers | Rotating category and JSON containing question and evidence reference |
| Single sentence, JSON | One deterministic sentence | Same original prompt, category and JSON task. This isolates the change in supplied context |
| Focused, version 6 | Same deterministic sentence | A short factual rewrite. Python binds the question to the exact sentence. Additional checks reject new terms, changes in negation, ambiguous references and unsupported definitions |

All three use the original minimum of two content words and 60% term support, exact evidence and quotation checks, numeric checks, 0.95 cosine and 0.8 Jaccard thresholds. The focused path also catches repeated template subjects with different articles. The final comparison changes several factors together. It cannot identify a unique effect of model size or the prompt example.

## MIT stage counts

Each cell is a count per generation source. Raw includes unparseable outputs. A missing template produces no candidate. A valid sentence number can still point to irrelevant text.

| Stage | Original Qwen | Single JSON Qwen | Focused Qwen | Original extractive | Focused extractive |
| --- | ---: | ---: | ---: | ---: | ---: |
| Raw | 9 | 9 | 9 | 3 | 3 |
| Structured parsing failures | 3 | 1 | N/A | N/A | N/A |
| Usable output structure | 6 | 8 | 9 | 3 | 3 |
| Invalid passage or sentence references | 0 | 0 | 0 | 0 | 0 |
| Missing evidence after parsing | 0 | 0 | 0 | 0 | 0 |
| Exact evidence mismatch rate | 0/6 | 0/8 | 0/9 | 0/3 | 0/3 |
| Rejected for insufficient shared terms | 5 | 4 | 2 | 0 | 0 |
| Other original support failures | 1 | 1 | 2 | 0 | 0 |
| Additional rewrite guard failures | — | — | 3 | — | — |
| Entered retrieval | 0 | 3 | 2 | 3 | 3 |
| Retrieval misses | — | 0 | 0 | 0 | 0 |
| Semantic duplicate rejection rate | — | 0/3 | 0/2 | 0/3 | 0/3 |
| Other duplicate rejections | 0 | 0 | 0 | 0 | 2 |
| Accepted before MMR | 0 | 3 | 2 | 3 | 1 |
| Final selections | 0 | 3 | 2 | 3 | 1 |

A dash denotes an inapplicable or unentered stage. The source passage is assigned by the program. Original **question-to-citation support failed for 6/6 parsed outputs**, despite zero literal evidence mismatches. In 2/6 cases a different sentence passed the original lexical check. That is a diagnostic signal of misalignment, not a human judgment. For the focused path the seven support rejections comprise two vague questions, two original support failures, two unsupported rewrites and one negation mismatch.

| Passage ID | Original model result | Focused model result |
| ---: | --- | --- |
| 0 | Malformed JSON | Insufficient support |
| 1 | No JSON object | Vague |
| 2 | Vague, another sentence passed | Selected first, Hybrid rank 1 |
| 3 | Vague | Unsupported rewrite |
| 4 | Vague | Insufficient support |
| 5 | Malformed JSON | Selected third, Hybrid rank 1 |
| 6 | Insufficient support | Unsupported rewrite |
| 7 | Vague | Negation mismatch |
| 8 | Vague, another sentence passed | Vague |

### Final MIT list

| Rank | Question | Source | Evidence location |
| ---: | --- | --- | --- |
| 1 | What is one necessary component of deep learning? | Qwen | Passage 2, sentence 2. Neural networks |
| 2 | What does the recording say about “Machine learning”? | Extractive | Passage 0, sentence 3. Early experience studying machine learning |
| 3 | What percentage of the grade is a final project? | Qwen | Passage 5, sentence 2. 35% |

All three evidence passages ranked first for their respective questions. The original list had three templates about machine learning, neural networks and the final project. The focused run removed one template with identical evidence and one repeating the final project subject. Neither list exhausted the five available slots. MMR ordered the accepted items without discarding any.

## Comparison across available indexed recordings

Numbers in paired columns are Qwen / extractive. Generation time sums model calls after warm-up. Pipeline time also includes validation, embeddings, retrieval, duplicate checks, MMR and tracing. Template extraction took under 2 ms per recording in these runs. Both generation paths share embedding and retrieval costs.

| Source | Strategy | Raw | Accepted | Selected | Model seconds | Pipeline seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| MIT 5:10 | Original | 9 / 3 | 0 / 3 | 0 / 3 | 13.46 | 13.68 |
| MIT 5:10 | Single JSON | 9 / 3 | 3 / 1 | 3 / 1 | 15.30 | 15.56 |
| MIT 5:10 | Focused | 9 / 3 | 2 / 1 | 2 / 1 | 19.05 | 21.48 |
| Lecture 0:48 | Original | 2 / 3 | 1 / 1 | 1 / 1 | 2.32 | 2.48 |
| Lecture 0:48 | Single JSON | 2 / 3 | 0 / 2 | 0 / 2 | 1.45 | 1.52 |
| Lecture 0:48 | Focused | 2 / 3 | 1 / 1 | 1 / 1 | 0.92 | 0.99 |
| City gardens | Original | 3 / 3 | 2 / 1 | 2 / 1 | 3.27 | 3.44 |
| City gardens | Single JSON | 3 / 3 | 2 / 3 | 2 / 3 | 6.74 | 7.11 |
| City gardens | Focused | 3 / 3 | 0 / 3 | 0 / 3 | 1.32 | 1.37 |
| NASA 0:35 | Original | 1 / 0 | 0 / 0 | 0 / 0 | 2.35 | 2.36 |
| NASA 0:35 | Single JSON | 1 / 0 | 0 / 0 | 0 / 0 | 0.97 | 0.97 |
| NASA 0:35 | Focused | 1 / 0 | 0 / 0 | 0 / 0 | 0.51 | 0.51 |

Templates are generated alongside model questions. They are evaluated after model questions, so duplicate decisions favor the model. For both original and focused runs the extractive share was 5/8 final items. One of four sources was entirely extractive in each run, shifting from MIT to City gardens. NASA returned no suggestions in either run. The focused semantic duplicate rate was 1/12 candidates reaching deduplication across both sources of candidates, compared with 0/12 originally. The single semantic duplicate was a template on the short lecture. No valid candidate failed retrieval. On recordings with five or fewer passages, a top-five check provides little discrimination.

### Generation latency

The first comparison excluded 13.09 seconds of model warm-up. MIT median generation per question was 1.30 seconds originally and 0.61 seconds focused. A single 14.50-second focused call on passage 4 dominated that run. Its cause is unknown. It is included in the table.

I repeated generation on the same MIT index in focused, original, original, focused order after warm-up. The two focused runs took 4.75 and 4.15 seconds. The original runs took 9.86 and 9.64 seconds. Across all three measurements per strategy the median total generation time was 4.75 seconds focused and 9.86 seconds original. All repeats kept two focused model questions and zero original model questions. This is a local CPU observation with substantial timing variance.

## Interpretation and next checks

- **Prompt and model capacity.** Selecting evidence, obeying a JSON schema, matching an arbitrary question category and writing a grounded question were simultaneous demands on a small model. The single-sentence JSON control improved parsing to 8/9 on MIT. It also produced a circular grading question that passed lexical validation. The live strategy trades category variety for simpler factual questions with explicit support. A comparison with a larger model would be needed to isolate model capacity.
- **Context and segmentation.** Original MIT prompts used 138–252 tokens out of 2,048. No input was truncated and the longest output used 48 of 160 tokens. Overlapping passages sometimes started with a question, a partial sentence or a pronoun. The focused path favors complete sentences while preserving original passage IDs, timing and vectors. No change to search segmentation was needed.
- **Precision and recall.** A reasonable coursework question failed because “course” and “coursework” differ. Conversely, asking for a definition of a plant when the source describes its function can pass a word-overlap test. The focused path rejected both definition requests on City gardens and another unsupported rewrite. Qwen selected 3/15 overall in both runs. The evidence supports better MIT coverage, with no demonstrated overall quality increase.
- **Retrieval and diversity.** Retrieval agreement checks whether an existing search can recover the cited passage. It does not establish that the evidence entails the premise. MMR balances relevance and dissimilarity after filtering. Changing MMR or retrieval cannot repair missing JSON or citations rejected upstream.
- **Next evaluation.** Blindly label questions for answerability, specificity and usefulness on longer independent recordings. Review rejected paraphrases as well as accepted items before considering a semantic support check. Keep attention on false positives and empty lists.

See [reproduction commands and trace fields](recommendations.md#diagnose-a-local-index).
