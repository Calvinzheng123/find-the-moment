# Find the Moment

Search lectures, podcasts, and video recordings for an explanation, example, or sound. Results include the matched transcript, timestamps, and a playable clip with optional surrounding context.

The app keeps a recording library so transcripts and indexes can be reused. It combines Whisper transcription, EmbeddingGemma 2 embeddings, BM25 keyword retrieval, and a cross-encoder reranker. Audio embeddings handle non-speech queries such as laughter or applause.

## Run locally

Requires Python 3.11–3.13 and FFmpeg (including FFprobe). On macOS:

```bash
brew install ffmpeg
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python app.py
```

Open the local URL printed in the terminal. Model weights download on first use. Start with a short recording and turn off generated chapter titles for a faster first test.

The current implementation uses CUDA for embeddings when available. Transcription, reranking, and title generation run on CPU. Apple GPU acceleration is not configured.

## Explore the library

On [Home](docs/workspace.md), open **Add source → Try a demo**. Choose a demo card to preview its sample questions. The four transcript demos and the 18-second sound demo are original CC0 samples. Click **Import and explore**. Home selects the indexed source automatically. Search becomes available when indexing finishes. Accept a generated question or type one of these queries.

| Original sample | Try this | Evidence to check |
| --- | --- | --- |
| City gardens | What do rain gardens collect? | Runoff from sidewalks and roofs |
| A quieter studio | How did the guest reduce room echo? | Moving the microphone closer |
| Faster lookups | What happens with duplicate identifiers? | A later assignment can overwrite a value |
| Field notes | Which formats are available for export? | CSV and JSON |
| Two rising chimes | Two short rising electronic chimes | Select **Sounds** and listen at 6–8 seconds |

The first four are original untimed transcripts. The last is synthesized locally. These Find the Moment examples are provided under CC0 1.0. To extend [the catalog](find_the_moment/data/demos.json), add a title, lines and pairs of questions and zero-based line numbers. For real media, import an authorized file or link and preserve its attribution and license. The separate MIT example below provides playable lecture audio.

For your own sources, use **Add source** in the sidebar. Paste up to ten public links, one per line. **Preview links** shows available metadata. Preview a single RSS feed to choose an episode or a supported YouTube video to select an available caption track. Direct media, local uploads and UTF-8 TXT, VTT and SRT files are supported. Set optional media bounds before import. **Cancel remaining** can leave the active item running. Retry failed imports using the same input. Existing indexes are reused.

In **Library**, use the toolbar to find recordings. Check the cards you want to include and choose **Search selected**. Open **More actions** on a card for transcripts, chapter tools, export, rename or removal. Backup and restore are under **Settings → Data management**. On **Home**, generated and related questions run ordinary searches. Enable **Settings → Developer mode** to open diagnostics in **Insights**. This separates labeled tests, recommendation checks, local interactions and timings. You can export or clear local events there. See the [architecture](docs/architecture.md), [recommendation walkthrough](docs/recommendations.md), [event definitions](docs/event_tracking.md), [experiment design](docs/experimentation.md) and [phase review](docs/implementation_plan.md).

For local controls, leave CONFIDENCE_SUGGESTIONS_FLAG_NAME blank and set FTM_SHOW_SUGGESTIONS to true or false. Set FTM_GENERATE_QUESTIONS=0 to use extractive questions only. Generated suggestions reuse cached Qwen weights. Indexing and search still need their respective models. For offline operation set FTM_EMBEDDING_REVISION to a complete locally cached revision of the embedding model and use HF_HUB_OFFLINE=1. Keep the same model revision across indexing and querying.

**Insights** shows local conversion rates, recommendation diagnostics and cold and warm search timings. To try weak-match rejection, select one recording, open **Settings → Relevance filter · experimental**, calibrate, and enable **Hide weak matches when calibrated**. Leave the Developer cutoff blank. See the [search review](docs/search-review.md) for labeled examples, limitations, cache behavior and replay commands.

### Try a public podcast

In **Add source → Paste URL**, paste the [RSS feed](https://www.nasa.gov/feeds/podcasts/houston-we-have-a-podcast) linked from [NASA’s Houston We Have a Podcast](https://www.nasa.gov/podcasts/houston-we-have-a-podcast/).

```text
https://www.nasa.gov/feeds/podcasts/houston-we-have-a-podcast
```

1. Open **Optional excerpt and chapter settings** and set End to `0:35` for a quick playback check. Excerpts limit processing, but the app still downloads the media file.
2. Click **Preview links**. Pick one episode. The preview updates to show its title, available duration and whether that interval is saved.
3. Click **Import and explore**. Home selects the indexed source automatically. Search for a phrase from the introduction and press **Play moment**. Try a longer excerpt for more question candidates.
4. Leave **Settings → Developer mode → Confidence cutoff** empty to see all ranked results. An explicit zero can suppress negative reranker scores.

## Try a five-minute demo

From the repo root, run these commands in the project environment before starting Gradio.

```bash
python -m find_the_moment.demo
python app.py
```

The demo prepares the first 5:10 of [MIT OpenCourseWare, 6.7960 Deep Learning,
Fall 2024, Lecture 1](https://ocw.mit.edu/courses/6-7960-deep-learning-fall-2024/resources/mit6_7960f24_lec01_mp4/)
([CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)).
The first run needs FFmpeg, network access and the usual transcription and embedding models.
Later runs reuse the saved index. Restart Gradio after adding the sample.

On **Home**, click one of the MIT examples below. Each button selects the excerpt,
keeps your speech ranking, and uses standard passages with 15 seconds of extra
context. Choose **Play moment** to follow the synchronized transcript.

| Question | What to listen for | Approximate answer |
| --- | --- | --- |
| Defining deep learning | Neural networks and differentiable programming | 1:15–2:08 |
| How grades work | 65% problem sets and 35% final project | 2:51–3:10 |
| Project pitfalls | Why a compute-heavy project may be impractical | 4:26–4:50 |

To compare rankings, rerun the same question with **Hybrid** and **Hybrid + reranker**.
Enable **Settings → Developer mode** to inspect **Ranking details** below the results. Both methods can
return the same first clip. **Auto (Confidence)** shows the selected method and source.

## Play a search result

Select your recordings in **Home → Sources** and submit a query. Use **Play moment** on any ranked card or **View transcript** to open the synchronized player. Transcript-only sources show text without playback.

Each result shows **Match**, the interval that ranked for your query, and **Clip**, the interval the player uses after applying your playback strategy and extra context. New video uploads and direct video imports retain their original footage so FFmpeg can cut that interval into an MP4. Audio recordings, YouTube URL imports that save audio, and older library entries play the same interval as an audio clip. To get video clips from an older entry, import the original video file.

## Features

- Search one recording or a collection, using speech, sounds, or both.
- Browse automatic topic sections; rename, split, merge, or adjust them.
- Correct transcripts and rebuild their indexes.
- Play a short match, a wider explanation, or a full topic section.
- Navigate with a timeline and synchronized transcript.
- Save bookmarks and export or restore the recording library.
- Compare retrieval methods, playback coverage, and confidence cutoffs on a [four-recording benchmark](docs/evaluation.md#cross-recording-benchmark).

## Optional Spotify Confidence ranking

Install with `python -m pip install -e .` from the repository root. The app and
`python check_confidence.py` read these settings from your shell or local `.env`.
Keep credentials out of Git and use hosting secrets on a shared deployment.

```dotenv
CONFIDENCE_CLIENT_SECRET=
CONFIDENCE_FLAG_NAME=ftm-search-reranker
CONFIDENCE_USER_ID=ftm-local-test
```

Set the secret privately using your Confidence backend integration. The flag name
and user ID above are the defaults. This single-owner app uses one targeting ID
for all searches. Restart after changing environment settings.

The [official Python provider](https://pypi.org/project/confidence-openfeature-provider/0.14.0/)
is pinned to 0.14.0 for client-secret-only support. Version 0.15 requires a
matching encryption key. If your integration uses encrypted resolver state,
also set `CONFIDENCE_ENCRYPTION_KEY` privately. Without it, 0.14 requests
unencrypted resolver state over HTTPS. If initial sync reports HTTP 404,
check the backend credential, state encryption settings and access to the flag.

### Diagnose a fallback

Run `.venv/bin/python check_confidence.py --debug` from the repository root.
This uses the same project interpreter even when the virtual environment is
inactive. If the SDK is missing, install the project with
`.venv/bin/python -m pip install -e .`. The check reports package versions,
setting sources, HTTP response codes when available, readiness, exception
types and evaluation error codes. It omits credentials and raw SDK messages.

A shell setting takes precedence even when empty. If a stale setting is shown,
unset it in that shell and rerun the check. OpenFeature can report `READY`
when Confidence failed to load its initial state. Check **Confidence readiness**
and **Resolution source** before interpreting the Boolean.

### Verify both variants

1. In the Confidence dashboard, open **Flags** and select `ftm-search-reranker`.
   Confirm that two variants have Boolean **enabled** values of `false` and `true`.
2. Create or edit a targeting rule for `user_id` equal to `ftm-local-test`
   (or your configured ID). Give it priority over broader matching rules.
   Serve the `false` variant to that user and publish the change.
3. Run `python check_confidence.py`. Look for `Resolution source: Confidence`,
   `false` and `Hybrid`. The script loads neither Gradio nor ML models.
   It exits with status 1 on fallback. A fallback `true` tells you the local
   default was used and leaves the remote value unknown.
4. Run `python app.py`. Under **Settings → Developer mode → Speech ranking**, select **Auto (Confidence)** and
   run a **Spoken content** or **Both** search. Check the ranking and source
   in **Ranking details**. Switch the rule to the `true` variant, publish,
   and repeat the check and search. Expect **Hybrid + reranker**. Allow time
   for the running provider to sync (normally about 30 seconds).
   Disabling the rule can cause fallback instead of selecting `false`.

### How ranking is selected

With a configured secret, **Auto (Confidence)** is the default. Otherwise the
dropdown starts on **Hybrid + reranker**. Manual selections bypass Confidence.
For Auto speech searches, `web.py` calls `feature_flags.py` before `Engine.search`.
The module uses the ID as both the OpenFeature targeting key and `user_id`
attribute. Only a successful Boolean match for `<flag name>.enabled` selects
a variant. Search text and recordings stay out of the flag context.

The first configured flag lookup starts one provider per process and waits up to
three seconds for readiness. Later searches evaluate locally against synced
state. During a sync outage the SDK may continue using its last available state.
Missing configuration, unavailable state, initialization errors, unmatched rules
and evaluation errors all use **Hybrid + reranker**. OpenFeature shuts down at
process exit. Exposure collection and flag log delivery are disabled.

**Sounds** skips evaluation. The engine and offline benchmarks keep the original
four ranking methods. If the local cross-encoder fails, the engine returns
Hybrid results and the status shows that separate fallback.

## Development

```bash
python -m pip install -e ".[dev]"
ruff check .
ruff format --check .
python -m unittest discover -s tests -v
```

Tests use controlled model outputs and do not download weights. They cover storage, retrieval, corrections, chapter edits, bookmarks, backups, and evaluation caching. Model quality must be measured on real recordings.

## Project layout

```text
app.py                 Local and Hugging Face entry point
find_the_moment/       Application package
tests/                Offline workflow tests
notebooks/             Colab runner
docs/                 Evaluation and deployment notes
```

The app reads the repository-root `.env` at startup. Existing environment variables take precedence. See [.env.example](.env.example).

## Notes

This is a single-owner library. Everyone with access to the app can see its saved recordings. Use a private Space or configure `APP_PASSWORD` when sharing it.

YouTube downloads can be blocked; file upload is the fallback. Video search uses audio, not slides or frames. Chapters and summaries need review, and nearest matches do not establish that requested content is present.

Saved data lasts only as long as the underlying disk. Back up the library before replacing a Colab runtime or hosting container.

See [evaluation](docs/evaluation.md), [Colab setup](docs/colab.md), and [Hugging Face deployment](docs/huggingface.md).
