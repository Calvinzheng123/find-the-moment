# Media workspace redesign

## Implementation plan

1. Replace the oversized banner and horizontal tabs with a collapsible source rail, a search canvas and an on-demand playback panel. Use native Gradio controls, reusable theme tokens and scoped selectors.
2. Route links and dropped files into a separate preview. Require an import click, select successful imports and reuse existing question and search callbacks.
3. Consolidate the two clip players. Keep results visible beside synchronized playback. Move administrative controls into Library, Settings and Insights.
4. Run offline checks and exercise the actual app with a disposable library at desktop and phone widths. Inspect screenshots before and after.

## Run locally

From the repository root with the existing virtual environment and cached embedding revision, run

```bash
FTM_EMBEDDING_REVISION=914f7f89142e33e77833254d9c9b90c3cef7303b \
.venv/bin/python app.py
```

Open the local address printed by Gradio. Paste [NASA's podcast feed](https://www.nasa.gov/feeds/podcasts/houston-we-have-a-podcast) into Home, press Enter and pick an episode. For a short demo try **Beyond the Spark** from 2:00 to 5:00. Choose **Import and explore**. The importer downloads the media after confirmation and uses the range for processing. Home focuses the search field as soon as indexing finishes. Questions appear as they become available. Short excerpts can yield fewer questions. Choose one and press **Play moment**.

Cmd/Ctrl+K focuses search. Cmd/Ctrl+Enter submits. Up and down move between cards when a result control has focus. Escape closes the source preview or mobile menu. Use **Menu** to expand the workspace, **Hide** to dismiss the player and **View transcript** to reopen it. On phones, select a moment to reveal the player above the results.

## Implementation and tradeoffs

The original banner, horizontal navigation, settings and duplicate players competed with search. Home now gives the available width to discovery until a search produces results. The left rail and Library use stored metadata and source-type icons. Preview artwork depends on the provider. Recent sources and the optional recent searches panel are session-local. Search maintains the existing in-memory question context even with display of recent topics off.

- `workspace.py` renders the rail and source cards and resolves suggestion IDs against the current Gradio session. `web.py` binds navigation, search, imports, playback and Settings. One submission listener allows one in-flight request. Search and result changes share a serialized queue. Cards check their immutable result IDs before acting.
- `import_ui.py` reuses the existing preview, duplicate and import functions. `library_ui.py` filters the local catalog and exposes source actions. Multi-file URL batches run in sequence. Canceling can leave the active item running.
- `question_ui.py` displays cached recommendations and polls while generation is pending. `result_ui.py` renders the ranked snapshot. Developer mode exposes ranking controls and scores, analytics and evaluation. Hiding the controls retains a manual selection. Select Auto again to resume remote control.
- `ui_assets.py` contains theme tokens, responsive rules and browser playback handlers. The timeline uses recording time. Video and audio clips use relative time plus their start offset. A transcript jump outside the clip plays full-recording audio, so the video frame stays at the clip. Gradio still displays native clip controls alongside the recording clock. Seeking across a long recording may require loading its audio. Playback events use the clip's play callback.
- Gradio 5.49.1 requires DOM access for shortcuts, dropped files and media elements, including shadow DOM. Recheck these after upgrades. Browser autoplay policy may require a second press of Play. Settings and panel state reset on reload. Source-type icons avoid fetching remote images every time a card renders.

## Verification

The offline suite includes routing, attribution, escaping, scoped search, duplicate detection for an episode range, filtering, stale results and transcript timestamps in `tests/test_workspace.py`. Run

```bash
HF_HUB_OFFLINE=1 GRADIO_ANALYTICS_ENABLED=False MEDIA_LIBRARY_DIR=$(mktemp -d) \
CONFIDENCE_CLIENT_SECRET='' CONFIDENCE_ENCRYPTION_KEY='' \
.venv/bin/python -B -m unittest discover -s tests
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Chrome checks used disposable catalogs. An empty catalog accepted the NASA feed, a three-minute excerpt and a suggested question that led to audio playback. A second catalog combined an MIT video and NASA audio. Checks covered a saved duplicate range, source activation, a manual multi-source search, suggested and related attribution, Confidence resolution, clip playback, transcript seeking, keyboard navigation, a bookmark and grid/list views. Reviewed 1440×900, 1280×800, 1024×768 and 390×844 layouts. The mobile check used a Chrome viewport. No physical phone or Safari test was performed.

## Future frontend

Keep the engine, index and SQLite operations in Python. First extract typed search snapshots, preview and job-status responses from the Gradio callbacks. Preserve the existing search, impression and result IDs as contract tests. A dedicated frontend could then own a single media element, virtualized transcript and source drawer. Use request IDs and cancellation for overlapping searches and test real media events before migrating the remaining settings and evaluation screens.
