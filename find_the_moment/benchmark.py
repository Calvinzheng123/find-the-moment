"""Run the recording-disjoint MIT lecture benchmark with the production search engine."""

import argparse
import hashlib
import json
import platform
import subprocess
import tempfile
from importlib.metadata import version
from pathlib import Path

from .engine import Engine
from .evaluation import run_benchmark
from .storage import Store

DEFAULT_MANIFEST = Path(__file__).parent / "data" / "mit_benchmark.json"


def prepare_recordings(engine, recordings, media_dir, progress):
    ids, scopes = {}, {"development": [], "test": []}
    for recording in recordings:
        source = media_dir / recording["filename"]
        if not source.is_file():
            raise ValueError(f"Missing {source.name}. Download it from {recording['media_url']}")
        with source.open("rb") as media:
            digest = hashlib.file_digest(media, "sha256").hexdigest()
        if digest != recording["sha256"]:
            raise ValueError(f"{source.name} differs from the benchmark source file.")
        key = recording["key"]
        if key in ids or recording["split"] not in scopes:
            raise ValueError(f"Invalid recording key or split for {key}.")
        print(f"Preparing {key} · {recording['title']}", flush=True)
        with tempfile.TemporaryDirectory() as folder:
            excerpt = Path(folder) / f"mit-6.7960-{key}.wav"
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    str(source),
                    "-vn",
                    "-t",
                    str(recording["duration_seconds"]),
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-c:a",
                    "pcm_s16le",
                    str(excerpt),
                ],
                check=True,
            )
            rid, message = engine.import_recording(str(excerpt), "", False, progress)
        print(message, flush=True)
        ids[key] = rid
        scopes[recording["split"]].append(rid)
    return ids, scopes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media-dir", required=True, type=Path, help="Directory with source MP4s")
    parser.add_argument(
        "--output", required=True, type=Path, help="Directory for CSV and JSON reports"
    )
    parser.add_argument(
        "--library-dir", type=Path, help="Reusable library, defaults to OUTPUT/library"
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    recordings = manifest["recordings"]
    engine = Engine(Store(args.library_dir or args.output / "library"))

    def model_progress(*_args, **_kwargs):
        pass

    def report_progress(value, *, desc):
        if round(value * 100) % 25 == 0 or value == 1:
            print(desc, flush=True)

    ids, scopes = prepare_recordings(engine, recordings, args.media_dir, model_progress)
    sources = {recording["key"]: recording["source"] for recording in recordings}
    cases = [
        dict(case, recording_id=ids[case["recording"]], source=sources[case["recording"]])
        for case in manifest["cases"]
    ]
    environment = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "packages": {
            name: version(name)
            for name in ("torch", "sentence-transformers", "transformers", "faster-whisper")
        },
    }
    _, csv_path, json_path = run_benchmark(
        engine,
        cases,
        scopes,
        args.output,
        report_progress,
        metadata={
            "recording_ids": ids,
            "recordings": recordings,
            "environment": environment,
            "label_review": manifest.get("label_review"),
        },
    )
    print(f"Per-query results: {csv_path}\nSummary: {json_path}")


if __name__ == "__main__":
    main()
