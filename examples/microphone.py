"""Live TinyASR transcription from a microphone. Press Ctrl+C to finish."""
import argparse
import array
import queue
import sys

from aria import Engine


class PCMResampler:
    """Stateful linear resampling of mono int16 samples to float32-scale values."""
    def __init__(self, input_rate, output_rate=16000):
        if input_rate <= 0 or output_rate <= 0:
            raise ValueError("sample rates must be positive")
        self.input_rate = input_rate
        self.output_rate = output_rate
        self.base = 0
        self.next_num = 0
        self.pending = []

    def push(self, samples):
        self.pending.extend(samples)
        end = self.base + len(self.pending) - 1
        result = []
        while self.next_num < end * self.output_rate:
            index, fraction = divmod(self.next_num, self.output_rate)
            i = index - self.base
            a, b = self.pending[i], self.pending[i + 1]
            result.append((a + (b - a) * fraction / self.output_rate) / 32768)
            self.next_num += self.input_rate
        if self.pending:
            keep = min(self.next_num // self.output_rate, end)
            self.pending = self.pending[keep - self.base:]
            self.base = keep
        return result


def words_text(words):
    text = ""
    for word in words:
        if text and not word.get("join", False):
            text += " "
        text += word["text"]
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=["en", "fa", "de"], default="en")
    parser.add_argument("--device", help="PortAudio input device index or name")
    parser.add_argument("--list-devices", action="store_true")
    parser.add_argument("--capture-rate", type=int, default=16000,
                        help="Microphone rate in Hz (resampled to 16000)")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    try:
        import sounddevice as sd
    except ImportError:
        parser.exit(1, "Install microphone support with pip install -r workers/requirements-mic.txt\n")
    if args.list_devices:
        print(sd.query_devices())
        return
    if args.capture_rate <= 0 or not 1 <= args.threads <= 256:
        parser.error("capture-rate must be positive and threads must be between 1 and 256")
    device = int(args.device) if args.device and args.device.isdigit() else args.device
    try:
        sd.check_input_settings(device=device, channels=1, dtype="int16", samplerate=args.capture_rate)
    except Exception as exc:
        parser.exit(1, f"Cannot open microphone at {args.capture_rate} Hz: {exc}\n"
                       "Try --list-devices or --capture-rate 48000.\n")

    chunks = queue.Queue(maxsize=100)
    dropped = [0]

    def callback(indata, frames, time_info, status):
        if status:
            dropped[0] += 1
        try:
            chunks.put_nowait(bytes(indata))
        except queue.Full:
            dropped[0] += 1

    resampler = PCMResampler(args.capture_rate)
    tty = sys.stdout.isatty()
    partial_visible = False

    def show_events(events):
        nonlocal partial_visible
        for event in events:
            kind = event["type"]
            if kind == "commit":
                if partial_visible:
                    print("\r\033[2K", end="")
                    partial_visible = False
                print(words_text(event["words"]), flush=True)
            elif kind == "partial" and tty:
                text = words_text(event.get("open", []) + event.get("tail", []))
                print("\r\033[2K" + text, end="", flush=True)
                partial_visible = True
            elif kind == "replace":
                print("\r\033[2K" if tty else "", end="")
                partial_visible = False
                print(words_text(event["words"]), flush=True)

    try:
        with Engine() as engine:
            sid = engine.call("stream_open", "tinyasr", language=args.language,
                              sample_rate=16000, options={"threads": args.threads})["stream_id"]
            options = {"stream_id": sid}
            try:
                with sd.RawInputStream(device=device, samplerate=args.capture_rate, channels=1,
                                       dtype="int16", blocksize=max(1, args.capture_rate // 10),
                                       callback=callback):
                    print("Listening. Press Ctrl+C to finish.", file=sys.stderr, flush=True)
                    while True:
                        try:
                            data = chunks.get(timeout=0.25)
                        except queue.Empty:
                            continue
                        pcm = array.array("h")
                        pcm.frombytes(data)  # PortAudio int16 uses native byte order.
                        samples = resampler.push(pcm)
                        if samples:
                            result = engine.call("stream_push", samples=samples, options=options)
                            show_events(result["events"])
            except KeyboardInterrupt:
                pass
            except BaseException:
                engine.call("stream_close", options=options)
                raise
            if partial_visible:
                print("\r\033[2K", end="")
            final = engine.call("stream_finish", options=options)
            print("Final:", final["text"], flush=True)
            if dropped[0]:
                print(f"Warning: {dropped[0]} capture overruns or dropped blocks.", file=sys.stderr)
    except Exception as exc:
        parser.exit(1, f"Microphone transcription failed: {exc}\n")


if __name__ == "__main__":
    main()
