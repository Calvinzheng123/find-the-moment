# Media discovery architecture

Run one Gradio process per library. The browser holds UI controls, while Gradio keeps each session's result snapshots, recent queries and random IDs on the server. All sessions share the same files, catalog and lazy model instances. Use this as a private, single-owner application.

## From a link to searchable text

1. In `import_ui.py`, preview up to ten public links. For a podcast, preview one RSS feed, then choose its enclosure. For YouTube, choose a detected VTT language or Whisper. A missing duration or creator stays blank. Excerpts accept seconds or mm:ss and apply to media.
2. `remote.py` resolves each host, rejects non-public destinations, connects to the checked address and verifies the TLS hostname for HTTPS. It rechecks redirects and secondary fetches. Limits include six request hops, 8-second connect and 25-second read timeouts, a five-minute streaming budget per fetch, and byte limits. DNS, inference and full imports can take longer. YouTube is limited to supported hosts and single downloadable HTTPS streams. Use only sources you have permission to process.
3. `importer.py` normalizes YouTube IDs and keys remote imports by canonical link and bounds. `media.py` uses FFmpeg to produce local audio and retain video when available. Store deduplicates content. Reimporting the same link reuses the index, including any corrections. Download size limits apply before trimming. A failed index may leave a saved source marked **Not indexed** for retry.
4. Text imports accept UTF-8 up to 2 MB. SRT and VTT carry their own timing. Plain text uses chunks of up to 100 words per line with null times. Only media provides playback and sound search. For captions on a media excerpt, subtract the excerpt offset and clamp to its duration.
5. `engine.py` builds passages, document vectors and timed chapters. An active index points at an immutable generation. The UI queues one import at a time. Cancel stops remaining items and an active operation may finish. Transcription has its own lock. Other shared model operations can delay searches. Question generation runs separately after indexing.

## Query path

Search, suggestion and related buttons converge on `web.search`. Auto resolves the speech ranking before `Engine.search`. Keyword uses BM25, Semantic uses query/document embeddings, Hybrid combines lexical and semantic retrieval and the cross-encoder can reorder the shortlist. See `core.retrieve` for the existing scoring rules. Sound retrieval uses the audio index and bypasses speech ranking. Playback boundaries expand the chosen match independently of scoring.

`result_ui.py` binds actions to result IDs in the current snapshot. `ui_assets.py` uses discrete markers because only retrieved matches have comparable scores. Click a chapter, match or bookmark to seek the full recording. Clip playback uses a time offset for transcript highlighting. Browser playback policies may require pressing the native player control.

## SQLite changes

Store applies idempotent CREATE TABLE IF NOT EXISTS on open and after restore. Existing recording IDs and directory layouts remain valid. A missing source row defaults to media.

| Added table | Purpose |
| --- | --- |
| sources | Kind, creator, excerpt offset and media presence by recording ID |
| origins | Digest of a canonical remote source and bounds mapped to recording ID |
| recommendations | One versioned JSON cache and index generation per recording |
| events | Unique event ID and versioned JSON payload |

Indexes, media and backups remain on disk. Backups include the database, event history, recommendation evidence and labels. Treat archives as private. Restore only trusted app backups. Removal deletes recording-specific assets and cache entries. Clear the event history separately. Keep a backup before changing the library or model revision.
