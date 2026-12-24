"""Supertonic 3 on the GPU (the CPU when CUDA is not there): a text is synthesized in chunks of whole sentences."""
import logging
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import onnxruntime
import supertonic.loader
from supertonic import TTS

from app import finnish, latvian, text
from app.audio import mp3_bytes, pcm_of_wav, wav_bytes
from app.voices import STYLES

log = logging.getLogger(__name__)

# Supertonic takes 0.7 to 2.0. Below about 0.8 it starts to say a word twice ("kella kella"): with the TalTech
# Whisper 8-12% of the words were wrong at 0.63, 4-7% at 0.7, 0-3% at 0.84 and 0-1.4% at the default 1.05.
# Above 1.4 it swallows words ("Kujuta ette, et puhastad oma tuba" -> "puhastatud tuba"): 1-6% at 1.47, even with
# 16 steps, 0-1.4% at 1.35. With the normal speed 1.05 the very fast 1.4 of CV is then 1.29 times the normal
# pace, the old voices had 1.30
MIN_MODEL_SPEED = 0.7
MAX_MODEL_SPEED = 1.35
# Twice the steps for the slow speeds: at 0.7 the errors went down from 4-7% to 0-2.7%, for twice the time
SLOW_SPEED = 0.95
SLOW_STEPS = 16
# between two chunks; Supertonic puts 0.3 s between its own chunks too
PAUSE_SECONDS = 0.3
# The longest text of one call, the chunk size of Supertonic itself. The sentences of a chunk get their intonation
# from each other: synthesized one by one, the answers of two sentences lost 0.09 of the UTMOS score (4.32 -> 4.23,
# 2026-11-16). The model takes about 1000 frames at most: a call of 1000 chars failed
MAX_CHUNK_CHARS = 300

# the languages of the service, each with its own numbers in words; Supertonic takes the same codes
TEXTS = {'et': text, 'fi': finnish, 'lv': latvian}
DEFAULT_LANGUAGE = 'et'

CUDA = 'CUDAExecutionProvider'
CPU = 'CPUExecutionProvider'


def chunks(sentences: list[str], limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """The sentences joined into chunks of up to the limit; a longer sentence is a chunk of its own (Supertonic
    splits it at its commas and spaces)."""
    result = []
    current = ''
    for sentence in sentences:
        if current and len(current) + 1 + len(sentence) > limit:
            result.append(current)
            current = sentence
        else:
            current = f'{current} {sentence}' if current else sentence
    if current:
        result.append(current)
    return result


def _load(threads: int, gpu: bool) -> TTS:
    if gpu:
        # the CUDA and cuDNN libraries are the pip wheels of NVIDIA: not on the library path of the system
        onnxruntime.preload_dlls()
        # Supertonic 1.3.1 has no setting for the providers yet (a TODO in its config); ONNX Runtime falls back to
        # the CPU by itself when CUDA does not start. The default options of CUDA were as fast as the others
        supertonic.loader.DEFAULT_ONNX_PROVIDERS = [CUDA, CPU]
    # the model is in the image (Dockerfile): nothing is downloaded at the start
    return TTS(auto_download=False, intra_op_num_threads=threads)


class Synthesizer:

    def __init__(self, gpu: bool, workers: int, threads: int, steps: int, rate: int, gain: float,
                 normal_speed: float):
        self._tts = _load(threads, gpu)
        self.on_gpu = self._tts.model.vector_est_ort.get_providers()[0] == CUDA
        if gpu and not self.on_gpu:
            log.warning('CUDA did not start: the voice is synthesized on the CPU')
        # On the GPU the chunks go one by one: four at once took as long, with twice the memory (1.3 GB with one,
        # 2.6 GB with four). On the CPU they run in parallel
        self.workers = 1 if self.on_gpu else workers
        self._pool = ThreadPoolExecutor(self.workers, thread_name_prefix='synth')
        self._styles = {name: self._tts.get_voice_style(voice_name=name) for name in STYLES}
        self._steps = steps
        self._rate = rate
        self._gain = gain
        self._normal_speed = normal_speed
        # the first runs of the ONNX sessions (on the GPU also the kernels of CUDA: about 7 s without their cache)
        # and of the converter (Vabamorf) are slow
        self.wav('Kell on 8.15. Tere!', 'F5', 1.0)
        # the dictionary of Voikko
        self.wav('Bussi tulee 5 minuutissa.', 'F5', 1.0, 'fi')
        log.info('Supertonic is ready on the %s: %d workers, %d threads, %d steps, %d Hz, gain %.2f, normal speed '
                 '%.2f', 'GPU' if self.on_gpu else 'CPU', self.workers, threads, steps, rate, gain, normal_speed)

    def model_speed(self, speed: float) -> float:
        """The speed of CV (0.6 very slow ... 1.0 normal ... 1.4 very fast) for Supertonic."""
        return min(MAX_MODEL_SPEED, max(MIN_MODEL_SPEED, speed * self._normal_speed))

    def unsupported(self, sentence: str) -> list[str]:
        return self._tts.model.text_processor.validate_text(sentence)[1]

    def wav(self, source: str, style: str, speed: float, language: str = DEFAULT_LANGUAGE) -> bytes | None:
        """The WAV of the text, None when it has nothing to say (only symbols)."""
        sentences = TEXTS[language].sentences(source, self.unsupported)
        if not sentences:
            return None
        pace = self.model_speed(speed)
        steps = SLOW_STEPS if pace < SLOW_SPEED else self._steps
        voice = self._styles[style]
        # a slower voice pauses longer
        pause_seconds = PAUSE_SECONDS * self._normal_speed / pace
        parts = self._in_turns(lambda chunk: self._chunk(chunk, voice, language, pace, steps, pause_seconds),
                               chunks(sentences))
        pause = np.zeros(int(pause_seconds * self._tts.sample_rate), dtype=np.float32)
        joined = [parts[0]]
        for part in parts[1:]:
            joined += [pause, part]
        return wav_bytes(np.concatenate(joined), self._tts.sample_rate, self._rate, self._gain)

    def _in_turns(self, job, items: list) -> list:
        """The results of the job for the items, in their order. A text keeps only as many chunks in the pool as the
        pool has workers (one on the GPU) and hands in the next chunk when one is done, so the texts take turns: a
        chat answer that comes meanwhile gets the worker after the chunk being synthesized. With all the chunks handed
        in at once it waited for the whole text before it: 67 chunks of a listening text of 20 000 chars, 20 s and
        more instead of 0.3 s."""
        waiting = deque()
        results = []
        for item in items:
            if len(waiting) == self.workers:
                results.append(waiting.popleft().result())
            waiting.append(self._pool.submit(job, item))
        results += [future.result() for future in waiting]
        return results

    def _chunk(self, chunk: str, voice, language: str, pace: float, steps: int, pause_seconds: float) -> np.ndarray:
        samples, _ = self._tts.synthesize(chunk, voice_style=voice, lang=language, speed=pace, total_steps=steps,
                                          max_chunk_length=MAX_CHUNK_CHARS, silence_duration=pause_seconds)
        return samples[0]

    def clip(self, lines: list[tuple[str, str]], pause_seconds: float, kbps: int,
             language: str = DEFAULT_LANGUAGE) -> tuple[bytes, float] | None:
        """The lines (voice style, text) of one language read one after the other with a pause between them: an MP3
        file and its length in seconds; None when no line has anything to say."""
        parts = []
        rate = self._rate
        for style, line in lines:
            wav = self.wav(line, style, 1.0, language)
            if wav is not None:
                pcm, rate = pcm_of_wav(wav)
                parts.append(pcm)
        if not parts:
            return None
        pause = np.zeros(int(pause_seconds * rate), dtype='<i2')
        joined = [parts[0]]
        for part in parts[1:]:
            joined += [pause, part]
        pcm = np.concatenate(joined)
        return mp3_bytes(pcm, rate, kbps), len(pcm) / rate
