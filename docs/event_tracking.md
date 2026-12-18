# Local event attribution

`events.py` inserts one JSON payload per UUID in a short SQLite transaction. Writes have a 200 ms busy timeout and fail softly. Schema version 1 includes UTC time, event name, session and pseudonymous user UUIDs. Both identities reset with a new Gradio session. The field allowlist excludes raw queries, transcripts, URLs, credentials and titles. Search history stays in session memory. User-entered evaluation labels and bookmarks are separate persistent library data.

| Events | Attribution |
| --- | --- |
| source_import_started, source_import_completed, source_import_failed | Session and recording ID when available |
| suggestions_displayed, suggestion_clicked | A list impression UUID connects a served list to a click |
| related_question_clicked | Starts a search with related origin |
| search_started, search_completed, search_failed | Fresh search UUID, scope, requested method, query source and applicable resolution, variant, timings and count |
| result_selected, clip_played, clip_bookmarked, relevance_feedback | Original search ID, recording, result UUID and one-based rank |

Example with abbreviated IDs. The list I1 yields a click and search S1. Its second result R2 is selected, played twice and marked relevant. All four actions retain S1 and R2. A follow-up creates S2 and returns zero matches. The two completed searches give 50% selection and 50% playback conversion, mean first rank 2, one relevant vote and 100% list CTR.

**Insights → Local interaction analytics** filters completed searches by UTC day (inclusive), recording in scope, effective method, origin and resolution. Actions join by search ID. Counts include successful zero-result searches. Selection, clip playback and bookmark rates divide the number of unique completed searches with each action by completed searches. First rank averages only searches with selections. Feedback counts individual votes. Latency percentiles use nonmissing samples per stage. New totals include first preview preparation and follow-ups through the point before completion logging. Older events lack temperature and exclude follow-ups. Browser rendering is excluded. Exclusive stage timers, model temperature and query and clip cache hits are described in the [search review](search-review.md). A calibrated rejection records zero displayed results and strong_match false. Opening the ranked candidates records nearest_revealed with the original search ID.

List CTR divides distinct served lists with a suggestion click by distinct lists served. Date and source filters apply to impressions because ranking is chosen later. Unchanged lists reuse their ID across refreshes. A served list may be offscreen. This is an approximation of exposure. Player play signals indicate a start, with no minimum listening time. Loading a preview does not count. Full-recording timeline seeks are outside this clip metric.

Use **Evaluation → Local event data** to export JSON or explicitly confirm clearing the table. Previously exported files and backups remain. No behavioral events are sent to Spotify.
