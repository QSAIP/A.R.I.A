from aria import Engine

with Engine() as aria:
    aria.synthesize("Hello from A.R.I.A.", "hello.wav", voice="af_heart")
    # After configuring TinyASR:
    # print(aria.transcribe("speech.wav", language="en")["text"])
