# Implementation plan

The existing Gradio entry point builds a shared Engine. Store keeps SQLite catalog rows and immutable transcript, chapter and NumPy index generations. Models loads Whisper, EmbeddingGemma, Qwen and the cross-encoder lazily. Core owns scoring and clip boundaries. Evaluation has saved labels and a separate development/test benchmark. Confidence resolves only the web ranking choice.

Keep those boundaries. Use native Gradio components, session state for interaction identity, a bounded worker for local recommendations, and additive SQLite tables for source metadata, question caches and events. Keep media optional, untimed text untimed, and original scoring intact. Migrate on open and after restore. Avoid storing request URLs in telemetry.

Each phase below records the files, design rationale and a manual check. Run unittest discovery, Ruff lint and format, a temporary-library Gradio build and diff checks after each stage. Use fake models, HTTP responses and flags for offline tests. Finish with real local media and browser smoke checks where available.

1. web, ui_assets, engine — four tabs, inline playback and diagnostic timing. Check expanded settings and manual ranking.
2. media, importer, storage — bounded public fetches and optional transcript sources. Check duplicate imports, failure and backup restore.
3. library UI and Store — filter cards and edit metadata by stable ID. Check rename and confirmation.
4. recommendations and Models — evidence grounded generation, retrieval validation and MMR. Check generation and invalidation.
5. results UI — ranked actions bound to each search snapshot. Check alternate results.
6. ui_assets — accessible timeline with playback position. Check keyboard seeking.
7. recommendations and web — session-aware follow-ups. Check history reset.
8. events and callbacks — local UUID attribution and feedback. Check play vs load.
9. evaluation and analytics — labeled top-five metrics and descriptive event aggregates. Check denominators and filters.
10. demo — original fixtures and documented sources. Check offline import.
11. feature_flags — optional suggestion visibility on the shared provider. Check local defaults, overrides and failure.

## Progress
- 1. Navigation and timings — offline suite, Ruff, construction and whitespace checks passed.
- 2. Validated sources, optional media and import queue — offline suite, Ruff, construction and whitespace checks passed.
- 3. Stable source cards and catalog actions — offline suite, Ruff, construction and whitespace checks passed.
- 4. Generation, validation, MMR and cache — offline suite, Ruff, construction and whitespace checks passed.
- 5. Snapshot-bound cards and feedback — offline suite, Ruff, construction and whitespace checks passed.
- 6. Chapter, match, bookmark and position markers — offline suite, Ruff, construction and whitespace checks passed.
- 7. Session-isolated related questions — offline suite, Ruff, construction and whitespace checks passed.
- 8. Interaction events — offline suite, Ruff, construction and whitespace checks passed.
- 9. Top-five labeled metrics and local analytics — offline suite, Ruff, construction and whitespace checks passed.
- 10. Original demo catalog and synthesized audio — offline suite, Ruff, construction and whitespace checks passed.
- 11. Optional visibility flag and local control — offline suite, Ruff, construction and whitespace checks passed.
- Integration review — offline suite, Ruff, construction and whitespace checks passed.
- Regression tests and recommendation filtering — offline suite, Ruff, construction and whitespace checks passed.
- Final milestone review — offline suite, Ruff, construction and whitespace checks passed.

## Milestone walkthrough

The starting branch already contained the working Confidence code in commit 665731f. The following review uses feature/media-discovery. Start the app from the repository root with `.venv/bin/python app.py`. For a clean test, prefix the command with `MEDIA_LIBRARY_DIR="$(mktemp -d)"`. Leave personal recordings in their usual directory.

| Phase | Files and design choice | Manual check |
| --- | --- | --- |
| 1 | web.py and ui_assets.py organize native controls into four tabs. engine.py measures retrieval and reranking separately to diagnose latency. | Run the same query with Keyword and Hybrid. Compare Developer Details and resize to mobile. |
| 2 | remote.py validates every destination. media.py normalizes media. importer.py and import_ui.py separate idempotent ingestion from queued UI operations. | Preview a public feed, choose one episode, import an excerpt and retry it. Check the duplicate status. |
| 3 | library_ui.py and storage.py separate stable identity from mutable display metadata. | Rename a demo, filter by title, select two sources, then test backup and restore in an empty test library. |
| 4 | models.py and recommendations.py reuse local generation and embeddings. Hybrid recoverability and MMR filter candidate questions. question_ui.py polls pending jobs. | Import City gardens, inspect the evidence in the transcript, correct a sentence and regenerate. Compare different MMR weights. |
| 5 | result_ui.py routes selection and votes by immutable result UUID, preserving attribution across UI updates. | Select the second result, bookmark it and verify its interval in Bookmarks after refreshing. |
| 6 | ui_assets.py and web.py align clip offsets with the full recording. Markers represent observed hits. | Use Tab and Enter on a match. Compare the cursor, highlighted transcript and native media time. |
| 7 | recommendations.py reuses cached question vectors with an evidence and chapter bonus. web.py keeps recent queries in Gradio state. | Click a related question. Verify a new search and clear the session history. Compare a second browser session. |
| 8 | events.py stores session, search and result identifiers so later actions can be joined without query text. | Export events before and after pressing Play. Inspect attribution and confirm loading alone produced no clip_played. |
| 9 | evaluation.py separates top-five library metrics from the historical benchmark. analytics.py groups outcomes by completed search. | Compare a labeled source across all four methods. Refresh analytics after replaying a clip and verify conversion counts the search once. |
| 10 | demo.py and data/demos.json provide reproducible examples with known answer excerpts. | Preview the five guides. Search Faster lookups for duplicate identifiers. Use Sounds on the chimes sample. |
| 11 | feature_flags.py keeps assignment separate from retrieval. Local controls make visibility testable offline. | Leave the second flag name blank. Restart with FTM_SHOW_SUGGESTIONS=false, then true. Compare manual and Auto ranking. |

## Verification record

The final local suite used Python 3.12.3, 66 passing tests, Ruff lint and formatting, Gradio construction and git diff whitespace checks. Run the [development commands](../README.md#development) to reproduce. Tests cover mocked inference, network and provider calls, including blocked private redirects and legacy archive migration.

A temporary library and loopback Chrome session exercised an approximately 48-second lecture WAV with cached Whisper, embedding and reranking models. Clip time advanced and a match marker started full-recording playback. The event table joined selection, play, relevance and bookmark to the manual search. A second run imported City gardens, clicked a generated question and then a related question. The two searches had separate IDs. The browser reported 390 pixels of document width at a 390-pixel viewport. A separate FFmpeg check trimmed a synthetic MP4 and rendered a clip. Qwen and extractive generation both produced accepted questions on the two test sources.

## Follow-up verification

The browser runs used a complete cached embedding revision because the latest local snapshot lacked tokenizer files. The Gradio test server used a temporary library with Confidence disabled.

- **Ranking flag.** A separate authorized live SDK check resolved true to Hybrid + reranker. Both providers reported READY in 0.94 seconds. The sandboxed check had returned fallback. No remote configuration was changed.
- **Podcast.** A dual-stack address issue surfaced during live verification. The transport now validates every address, prefers public IPv4 when available and passes explicit ports for IPv6. The NASA RSS preview returned 100 episodes. A 35-second excerpt yielded nine transcript segments. Retrying the same URL and bounds reused the recording.
- **Search.** Chrome exposed a zero cutoff submitted by the numeric control when the user had supplied no threshold. The optional text control preserves zero when explicitly entered. Repeating the same podcast search returned one result and playback advanced.
- **Sound.** The original chimes ranked first at 6–8 seconds with a two-second window and 6–12 seconds with the default window. This checks one synthetic example.
- **YouTube.** A public video required sign-in. The app now offers upload and transcript alternatives while keeping extractor diagnostics private. Full YouTube playback, the optional remote visibility flag and cross-browser playback remain unverified. No performance lift was measured.
- **MIT lecture.** A read-only check of the 5:10 index produced three extractive questions about machine learning, neural networks and the final project. Exact evidence was present in each case and the fixed Hybrid check recovered the supporting passages at ranks 1, 1 and 2. All nine Qwen proposals were filtered out. These are pipeline checks on one excerpt, with no independent human quality rating.
