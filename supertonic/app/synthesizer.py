"""Supertonic 3 on the CPU: the sentences of a text are synthesized in parallel and joined with pauses."""
import logging
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from supertonic import TTS

from app import text
from app.audio import wav_bytes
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
# between two sentences; Supertonic puts 0.3 s between its chunks
PAUSE_SECONDS = 0.3


class Synthesizer:

    def __init__(self, workers: int, threads: int, steps: int, rate: int, gain: float, normal_speed: float):
        # the model is in the image (Dockerfile): nothing is downloaded at the start
        self._tts = TTS(auto_download=False, intra_op_num_threads=threads)
        self._styles = {name: self._tts.get_voice_style(voice_name=name) for name in STYLES}
        self._pool = ThreadPoolExecutor(workers, thread_name_prefix='synth')
        self._steps = steps
        self._rate = rate
        self._gain = gain
        self._normal_speed = normal_speed
        # the first runs of the ONNX sessions and of the converter (Vabamorf) are slow
        self.wav('Kell on 8.15.', 'F5', 1.0)
        log.info('Supertonic is ready: %d workers of %d threads, %d steps, %d Hz, gain %.2f, normal speed %.2f',
                 workers, threads, steps, rate, gain, normal_speed)

    def model_speed(self, speed: float) -> float:
        """The speed of CV (0.6 very slow ... 1.0 normal ... 1.4 very fast) for Supertonic."""
        return min(MAX_MODEL_SPEED, max(MIN_MODEL_SPEED, speed * self._normal_speed))

    def unsupported(self, sentence: str) -> list[str]:
        return self._tts.model.text_processor.validate_text(sentence)[1]

    def wav(self, source: str, style: str, speed: float) -> bytes | None:
        """The WAV of the text, None when it has nothing to say (only symbols)."""
        sentences = text.sentences(source, self.unsupported)
        if not sentences:
            return None
        pace = self.model_speed(speed)
        steps = SLOW_STEPS if pace < SLOW_SPEED else self._steps
        voice = self._styles[style]
        parts = list(self._pool.map(lambda sentence: self._sentence(sentence, voice, pace, steps), sentences))
        # a slower voice pauses longer
        pause = np.zeros(int(PAUSE_SECONDS * self._normal_speed / pace * self._tts.sample_rate), dtype=np.float32)
        joined = [parts[0]]
        for part in parts[1:]:
            joined += [pause, part]
        return wav_bytes(np.concatenate(joined), self._tts.sample_rate, self._rate, self._gain)

    def _sentence(self, sentence: str, voice, pace: float, steps: int) -> np.ndarray:
        samples, _ = self._tts.synthesize(sentence, voice_style=voice, lang='et', speed=pace, total_steps=steps)
        return samples[0]
