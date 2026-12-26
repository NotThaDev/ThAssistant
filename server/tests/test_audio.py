import numpy as np

from app.audio import EndOfUtterance, OpusDecoder, OpusEncoder, resample


def _sine(freq, seconds, rate):
    t = np.arange(int(seconds * rate)) / rate
    return (np.sin(2 * np.pi * freq * t) * 12000).astype(np.int16)


def _dominant_freq(x, rate):
    spectrum = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return np.fft.rfftfreq(len(x), 1 / rate)[np.argmax(spectrum)]


def test_opus_round_trip_keeps_tone_and_duration():
    pcm = _sine(440, 1.0, 24000)  # 24000 samples: not a whole number of 60 ms frames
    packets = OpusEncoder().encode(pcm)
    assert len(packets) == -(-len(pcm) // 1440)

    decoder = OpusDecoder()
    decoded = np.concatenate([decoder.decode(p) for p in packets])

    assert abs(len(decoded) - len(packets) * 960) < 960
    middle = decoded[len(decoded) // 4 : 3 * len(decoded) // 4]
    assert abs(_dominant_freq(middle, 16000) - 440) < 10


def test_corrupt_packet_returns_empty_and_does_not_raise():
    assert OpusDecoder().decode(b"\xff\x00garbage").size == 0


def test_resample_length():
    out = resample(np.zeros(24000, dtype=np.int16), 24000, 16000)
    assert out.dtype == np.int16
    assert abs(len(out) - 16000) <= 1


def test_end_of_utterance_never_ends_on_silence_and_stays_bounded():
    eou = EndOfUtterance()
    chunk = np.zeros(960, dtype=np.float32)  # 60 ms
    for _ in range(40 * 1000 // 60):
        assert eou.feed(chunk) is False
    assert eou.speech_started is False
    assert len(eou.audio) <= 16000 + 960
