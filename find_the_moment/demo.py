"""Prepare the short MIT OpenCourseWare example using the normal import pipeline."""

import json
import subprocess
import tempfile
from pathlib import Path

from .benchmark import DEFAULT_MANIFEST

DEMO_TITLE = "MIT 6.7960 - Introduction to Deep Learning.mp4"
EXAMPLES = {
    "L01-02": "Defining deep learning",
    "L01-03": "How grades work",
    "L01-04": "Project pitfalls",
}


def example_queries():
    cases = json.loads(DEFAULT_MANIFEST.read_text())["cases"]
    return [(EXAMPLES[c["id"]], c["query"]) for c in cases if c["id"] in EXAMPLES]


def main():
    from dotenv import load_dotenv

    from .engine import Engine

    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    engine = Engine()
    for recording in engine.store.list():
        if recording["title"] == DEMO_TITLE and engine.store.load_index(recording["id"]):
            print("The MIT example is ready. Open Search to try the three questions.")
            return
    lecture = json.loads(DEFAULT_MANIFEST.read_text())["recordings"][0]
    print("Preparing the first 5:10 of MIT 6.7960, Lecture 1.", flush=True)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / DEMO_TITLE
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                lecture["media_url"],
                "-t",
                "310",
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(path),
            ],
            check=True,
        )
        _, message = engine.import_recording(
            str(path), "", False, lambda value, desc: print(desc, flush=True)
        )
        print(message)


if __name__ == "__main__":
    main()

CHIME_SECONDS = 18
CATALOG = {
    d["title"]: d for d in json.loads((Path(__file__).parent / "data" / "demos.json").read_text())
}


def make_sample(folder, name):
    """Original examples created for this repository. No remote media required."""
    demo = CATALOG[name]
    if not demo.get("sound"):
        path = Path(folder) / (name + ".txt")
        path.write_text("\n".join(demo["lines"]), encoding="utf-8")
        return path
    import numpy as np
    import soundfile as sf

    path = Path(folder) / (name + ".wav")
    samples = np.zeros(CHIME_SECONDS * 16000)
    t = np.arange(16000) / 16000
    for second, hz in [(6, 523), (7, 784)]:
        samples[second * 16000 : (second + 1) * 16000] = (
            0.6 * np.sin(2 * np.pi * hz * t) * np.exp(-5 * t)
        )
    sf.write(path, samples, 16000)
    return path


def sample_guide(name):
    data = CATALOG[name]
    lines = ["Original Find the Moment sample · CC0 1.0"]
    for question, ref in data["examples"]:
        lines.append(question + " — " + (data["lines"][ref] if isinstance(ref, int) else ref))
    return "\n\n".join(lines)
