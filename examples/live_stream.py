"""Demonstrate native TinyASR streaming by feeding a WAV in 100 ms chunks."""
import argparse
import array
import sys
import wave
from aria import Engine

parser = argparse.ArgumentParser()
parser.add_argument("audio", help="16 kHz mono PCM16 WAV")
parser.add_argument("--language", default="en")
args = parser.parse_args()
with wave.open(args.audio, "rb") as f:
    if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (16000, 1, 2):
        parser.error("input must be 16 kHz mono PCM16 WAV")
    with Engine() as engine:
        sid = engine.call("stream_open", "tinyasr", sample_rate=16000,
                          language=args.language)["stream_id"]
        options = {"stream_id": sid}
        try:
            while data := f.readframes(1600):
                pcm = array.array("h", data)
                if sys.byteorder != "little":
                    pcm.byteswap()
                result = engine.call("stream_push", samples=[x / 32768 for x in pcm],
                                     options=options)
                for event in result["events"]:
                    print(event, flush=True)
        except BaseException:
            engine.call("stream_close", options=options)
            raise
        print("Final:", engine.call("stream_finish", options=options)["text"])
