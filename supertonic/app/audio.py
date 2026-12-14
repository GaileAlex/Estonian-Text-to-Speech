"""The WAV file of the answer."""
import io
import wave
from math import gcd

import lameenc
import numpy as np
from scipy.signal import resample_poly

# Above this level the peaks are rounded off instead of clipped: with the gain a plosive of a male voice may go
# over the full scale, the loudness of the speech stays the same
KNEE = 0.8


def wav_bytes(samples: np.ndarray, source_rate: int, rate: int, gain: float) -> bytes:
    """16-bit PCM mono at the given rate, the samples (floats in [-1, 1]) multiplied by the gain."""
    if source_rate != rate:
        common = gcd(source_rate, rate)
        samples = resample_poly(samples, rate // common, source_rate // common)
    pcm = (limited(samples * gain) * 32767).astype('<i2')
    out = io.BytesIO()
    with wave.open(out, 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm.tobytes())
    return out.getvalue()


def limited(samples: np.ndarray) -> np.ndarray:
    """The samples as they are up to the knee, above it bent towards 1 and never over it."""
    level = np.abs(samples)
    over = level > KNEE
    if not over.any():
        return samples
    bent = KNEE + (1 - KNEE) * np.tanh((level[over] - KNEE) / (1 - KNEE))
    result = samples.copy()
    result[over] = np.sign(samples[over]) * bent
    return result


def pcm_of_wav(data: bytes) -> tuple[np.ndarray, int]:
    """The 16-bit mono samples and the rate of a WAV file made by wav_bytes."""
    with wave.open(io.BytesIO(data), 'rb') as wav:
        return np.frombuffer(wav.readframes(wav.getnframes()), dtype='<i2'), wav.getframerate()


def mp3_bytes(pcm: np.ndarray, rate: int, kbps: int) -> bytes:
    """An MP3 file of 16-bit mono samples."""
    encoder = lameenc.Encoder()
    encoder.set_bit_rate(kbps)
    encoder.set_in_sample_rate(rate)
    encoder.set_channels(1)
    encoder.set_quality(2)
    return bytes(encoder.encode(pcm.astype('<i2').tobytes()) + encoder.flush())
