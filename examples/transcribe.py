"""Transcribe a PCM16 WAV using the configured TinyASR model."""
import argparse
from aria import Engine

parser = argparse.ArgumentParser()
parser.add_argument("audio", help="Path to a PCM16 WAV file")
parser.add_argument("--language", default="en", help="Language in the selected pack")
parser.add_argument("--threads", type=int, default=4)
args = parser.parse_args()
with Engine() as engine:
    result = engine.transcribe(args.audio, language=args.language, threads=args.threads)
    print(result["text"])
    for word in result["words"]:
        print(f'{word["start"]:.2f}–{word["end"]:.2f} {word["text"]}')
