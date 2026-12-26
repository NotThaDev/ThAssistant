from fractions import Fraction

import av
import numpy as np
from faster_whisper.vad import VadOptions, get_speech_timestamps

RATE_IN = 16000  # board -> server
RATE_OUT = 24000  # server -> board
FRAME_OUT = 1440  # 60 ms at 24 kHz
CHECK_EVERY = int(0.24 * RATE_IN)
VAD_WINDOW = 3 * RATE_IN
PRE_SPEECH = 1 * RATE_IN


def _vad_options(silence_ms: int) -> VadOptions:
    return VadOptions(min_silence_duration_ms=silence_ms, min_speech_duration_ms=150, speech_pad_ms=0)


class OpusDecoder:
    def __init__(self):
        self._codec = av.CodecContext.create("libopus", "r")
        self._codec.sample_rate = 48000
        self._codec.layout = "mono"
        # One resampler per instance: it keeps state between packets.
        self._resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE_IN)

    def decode(self, packet: bytes) -> np.ndarray:
        try:
            frames = self._codec.decode(av.Packet(packet))
        except av.FFmpegError:
            return np.zeros(0, dtype=np.float32)
        out = [f.to_ndarray().reshape(-1) for frame in frames for f in self._resampler.resample(frame)]
        return np.concatenate(out).astype(np.float32) if out else np.zeros(0, dtype=np.float32)


class OpusEncoder:
    def __init__(self):
        self._codec = av.CodecContext.create("libopus", "w")
        self._codec.sample_rate = RATE_OUT
        self._codec.layout = "mono"
        self._codec.format = "s16"
        self._codec.time_base = Fraction(1, RATE_OUT)
        self._codec.options = {"application": "voip", "frame_duration": "60"}
        self._pts = 0

    def encode(self, pcm: np.ndarray) -> list[bytes]:
        n_frames = -(-len(pcm) // FRAME_OUT)
        padded = np.zeros(n_frames * FRAME_OUT, dtype=np.int16)
        padded[: len(pcm)] = pcm
        packets = []
        for i in range(n_frames):
            frame = av.AudioFrame.from_ndarray(padded[i * FRAME_OUT : (i + 1) * FRAME_OUT].reshape(1, -1), format="s16", layout="mono")
            frame.sample_rate = RATE_OUT
            frame.pts = self._pts
            self._pts += FRAME_OUT
            # Input is always a whole frame, so libopus emits one packet per call (no lookahead to flush).
            packets.extend(bytes(p) for p in self._codec.encode(frame))
        return packets


def resample(pcm: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    if src_rate == dst_rate:
        return pcm.copy()
    resampler = av.AudioResampler(format="s16", layout="mono", rate=dst_rate)
    frame = av.AudioFrame.from_ndarray(pcm.reshape(1, -1), format="s16", layout="mono")
    frame.sample_rate = src_rate
    frame.pts = 0
    out = resampler.resample(frame) + resampler.resample(None)  # None flushes the buffered tail
    if not out:
        return np.zeros(0, dtype=np.int16)
    return np.concatenate([f.to_ndarray().reshape(-1) for f in out]).astype(np.int16)


class EndOfUtterance:
    def __init__(self, silence_ms=800, max_seconds=30):
        self._vad = _vad_options(silence_ms)
        self._silence_samples = int(silence_ms * RATE_IN / 1000)
        self._max_samples = int(max_seconds * RATE_IN)
        self.reset()

    def reset(self):
        self._buf = np.zeros(0, dtype=np.float32)
        self._total = 0  # absolute samples received since reset
        self._since_check = 0
        self._last_speech_end = 0  # absolute sample index
        self._ended = False
        self.speech_started = False

    @property
    def audio(self) -> np.ndarray:
        return self._buf

    def feed(self, samples: np.ndarray) -> bool:
        if self._ended:
            return True
        self._buf = np.concatenate([self._buf, samples.astype(np.float32, copy=False)])
        self._total += len(samples)
        self._since_check += len(samples)
        if self._since_check >= CHECK_EVERY:
            self._since_check = 0
            self._check()
        if not self.speech_started:
            # Waiting in silence must not grow memory: keep only the pre-speech roll.
            self._buf = self._buf[-PRE_SPEECH:].copy()
        if self._speech_ended() or len(self._buf) >= self._max_samples:
            self._ended = True
        return self._ended

    def _check(self):
        window = self._buf[-VAD_WINDOW:]
        window_start = self._total - len(window)
        segments = get_speech_timestamps(window, vad_options=self._vad)
        if segments:
            self.speech_started = True
            self._last_speech_end = window_start + segments[-1]["end"]

    def _speech_ended(self) -> bool:
        return self.speech_started and self._total - self._last_speech_end >= self._silence_samples


def speech_only(audio: np.ndarray) -> np.ndarray:
    """The parts of the audio with speech, slightly padded; empty when there is none."""
    parts = get_speech_timestamps(audio, vad_options=_vad_options(800))
    pad = int(0.4 * RATE_IN)
    keep = np.zeros(len(audio), dtype=bool)
    for part in parts:
        keep[max(0, part["start"] - pad) : part["end"] + pad] = True
    return audio[keep]
