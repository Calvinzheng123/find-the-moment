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

Under **Search**, click a question to run it. Each button selects the excerpt,
keeps your speech ranking, and uses standard passages with 15 seconds of extra
context. Press play on the result, then open **Playback** to follow the transcript.

| Question | What to listen for | Approximate answer |
| --- | --- | --- |
| Defining deep learning | Neural networks and differentiable programming | 1:15–2:08 |
| How grades work | 65% problem sets and 35% final project | 2:51–3:10 |
| Project pitfalls | Why a compute-heavy project may be impractical | 4:26–4:50 |

To compare rankings, rerun the same question with **Hybrid** and **Hybrid + reranker**.
Expand **All matches and ranking scores** to inspect the results. Both methods can
return the same first clip. **Auto (Confidence)** shows the selected method and source.

## Play a search result

Select your recordings in **Search** and submit a query. Press play on the first result or choose another under **Result to play**. The **Playback** tab shows the same result with its transcript and timeline.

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
4. Run `python app.py`. Under **Search**, select **Auto (Confidence)** and
   run a **Spoken content** or **Both** search. Check the ranking and source
   in the results status. Switch the rule to the `true` variant, publish,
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

The first Auto speech search starts one provider per process and waits up to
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
