# Feature controls and experiment design

The current integration resolves flags for a single configured identity. `feature_flags.py` shares one Spotify Confidence OpenFeature provider, passes the optional encryption key, bounds the first readiness wait and shuts down at process exit. The context carries the configured user ID as both targeting key and user_id. See the [setup and diagnostics](../README.md#optional-spotify-confidence-ranking).

| Control | false | true | Missing configuration or evaluation failure |
| --- | --- | --- | --- |
| ftm-search-reranker.enabled in Auto | Hybrid | Hybrid + reranker | Hybrid + reranker |
| ftm-suggested-questions.enabled when configured | Hide recommendations | Show recommendations | FTM_SHOW_SUGGESTIONS, default true |

Set CONFIDENCE_SUGGESTIONS_FLAG_NAME to the base name only when the remote flag exists. A blank name leaves visibility local. This controls the generated lists, including related questions. Curated demo guides are separate. Visibility does not disable indexing or background generation. FTM_GENERATE_QUESTIONS=0 skips Qwen and keeps extractive generation.

## Review now

Compare the same query and recording with manual methods under Advanced Settings. Check Developer Details for the actual ranking, including a local cross-encoder failure. Use the existing SDK smoke test to verify a configured assignment. The app creates no flags or allocation rules.

Use FTM_TRAFFIC_TYPE to label a run as local, synthetic, targeted or experiment. This is operator-supplied metadata. A successful targeting match alone says nothing about randomization. In exports, inspect traffic_type, requested_ranking_method, confidence_variant, effective_ranking_method and resolution_source together. A manual method, an SDK fallback and a model failure have different meanings. There is no stable participant identity or randomized study in this app.

## Design a future study

1. Choose one change, for example reranking. Hold suggestion visibility constant. Assign consenting users consistently by stable pseudonymous participant ID. Separate test IDs and manual overrides before enrollment. Log assignment at eligibility and exposure when displayed. Keep failures associated with assigned groups for an intention-to-treat analysis.
2. Predefine a primary outcome such as users with a relevant vote per eligible user. Monitor latency, empty results, logging loss, fallback and timestamp errors as guardrails. Check allocation ratios and missing events. Aggregate at the randomization unit to avoid counting correlated searches as independent observations.
3. Plan sample size and observation period before launch. Compare uncertainty intervals across randomized groups. A manual dashboard switch or one person's conversion rate cannot establish causal improvement.
4. A future consented connector could map the versioned event allowlist to Confidence, using event_id for idempotency and a separate assignment ID. Define retention and deletion first. The current app keeps behavioral data local and disables SDK exposure delivery.
