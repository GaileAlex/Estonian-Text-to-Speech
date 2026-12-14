"""Unit tests, run in the image: see README "Tests"."""
import io
import unittest
import wave

import numpy as np

from app import text
from app.audio import KNEE, limited, mp3_bytes, pcm_of_wav, wav_bytes
from app.synthesizer import MAX_CHUNK_CHARS, MAX_MODEL_SPEED, MIN_MODEL_SPEED, Synthesizer, chunks
from app.voices import LEGACY_VOICES, STYLES, style_of


def nothing_unsupported(_: str) -> list[str]:
    return []


class VoicesTest(unittest.TestCase):

    def test_old_names_get_the_agreed_styles(self):
        self.assertEqual('F5', style_of('kylli'))
        self.assertEqual('M2', style_of('albert'))
        self.assertEqual('M2', style_of('tambet'))
        self.assertEqual('F1', style_of('Mari'))

    def test_every_old_name_has_a_style(self):
        self.assertEqual(10, len(LEGACY_VOICES))
        self.assertTrue(set(LEGACY_VOICES.values()) <= set(STYLES))

    def test_styles_themselves_in_any_case(self):
        self.assertEqual('F2', style_of('f2'))
        self.assertEqual('M5', style_of(' M5 '))

    def test_unknown_name(self):
        self.assertIsNone(style_of('af_bella'))


class TextTest(unittest.TestCase):

    def test_numbers_and_times_in_words(self):
        self.assertEqual(['Kell on kaheksa viisteist.'], text.sentences('Kell on 8.15.', nothing_unsupported))

    def test_ordinal_range_stays_one_sentence(self):
        self.assertEqual(['Puhkus on esimesel kuni kolmandal mail.'],
                         text.sentences('Puhkus on 1.–3. mail.', nothing_unsupported))

    def test_sentences_are_split(self):
        self.assertEqual(['Ma ei saanud aru.', 'Palun korda veel kord aeglasemalt.'],
                         text.sentences('Ma ei saanud aru. Palun korda veel kord aeglasemalt.', nothing_unsupported))

    def test_symbols_without_speech_are_left_out(self):
        self.assertEqual(['Tere!'], text.sentences('Tere! ***', nothing_unsupported))

    def test_brackets_and_stars(self):
        self.assertEqual('Ma, nagu alati, joon kohvi.', text.speakable('Ma (nagu alati) joon *kohvi*.',
                                                                       nothing_unsupported))

    def test_star_between_numbers_is_a_multiplication(self):
        self.assertEqual('Kaks korda kolm on kuus.', text.speakable('2 * 3 on 6.', nothing_unsupported))

    def test_unsupported_characters_become_spaces(self):
        self.assertEqual('Tere ja head aega.', text.speakable('Tere ☺ ja head aega.', lambda s: ['☺']))


class AudioTest(unittest.TestCase):

    def test_quiet_samples_stay(self):
        samples = np.array([0.1, -0.5, KNEE])
        np.testing.assert_array_equal(samples, limited(samples))

    def test_peaks_stay_below_full_scale(self):
        result = limited(np.array([0.9, -1.3, 4.0]))
        self.assertTrue(np.all(np.abs(result) < 1.0))
        self.assertTrue(np.all(np.abs(result) > KNEE))
        self.assertLess(result[1], 0)

    def test_wav_is_16_bit_mono_at_the_rate(self):
        data = wav_bytes(np.zeros(44100, dtype=np.float32), 44100, 22050, 1.4)
        with wave.open(io.BytesIO(data)) as wav:
            self.assertEqual((1, 2, 22050, 22050), (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(),
                                                    wav.getnframes()))


class ChunksTest(unittest.TestCase):

    def test_short_answer_is_one_chunk(self):
        self.assertEqual(['Ma ei saanud aru. Palun korda veel kord.'],
                         chunks(['Ma ei saanud aru.', 'Palun korda veel kord.']))

    def test_sentences_are_never_cut(self):
        sentences = ['a' * 120 + '.', 'b' * 120 + '.', 'c' * 120 + '.']
        result = chunks(sentences)
        self.assertEqual([sentences[0] + ' ' + sentences[1], sentences[2]], result)
        self.assertTrue(all(len(chunk) <= MAX_CHUNK_CHARS for chunk in result))

    def test_long_sentence_is_a_chunk_of_its_own(self):
        long = 'x' * 400 + '.'
        self.assertEqual(['Tere!', long, 'Head aega!'], chunks(['Tere!', long, 'Head aega!']))

    def test_no_sentences_no_chunks(self):
        self.assertEqual([], chunks([]))


class SpeedTest(unittest.TestCase):

    def setUp(self):
        self.synthesizer = Synthesizer.__new__(Synthesizer)
        self.synthesizer._normal_speed = 1.05

    def test_normal_speed_of_cv_is_the_default_of_supertonic(self):
        self.assertAlmostEqual(1.05, self.synthesizer.model_speed(1.0))

    def test_faster_is_faster(self):
        self.assertGreater(self.synthesizer.model_speed(1.4), self.synthesizer.model_speed(1.2))
        self.assertGreater(self.synthesizer.model_speed(1.2), self.synthesizer.model_speed(1.0))
        self.assertLess(self.synthesizer.model_speed(0.8), self.synthesizer.model_speed(1.0))

    def test_limits_of_supertonic(self):
        self.assertEqual(MIN_MODEL_SPEED, self.synthesizer.model_speed(0.6))
        self.assertEqual(MAX_MODEL_SPEED, self.synthesizer.model_speed(3.0))


class Mp3Test(unittest.TestCase):

    def test_wav_comes_back_as_samples(self):
        samples = np.sin(np.linspace(0, 200, 22050)).astype(np.float32) * 0.5
        pcm, rate = pcm_of_wav(wav_bytes(samples, 22050, 22050, 1.0))
        self.assertEqual(22050, rate)
        self.assertEqual(22050, len(pcm))

    def test_mp3_is_much_smaller_than_the_samples(self):
        pcm = (np.sin(np.linspace(0, 2000, 22050 * 2)) * 8000).astype('<i2')
        mp3 = mp3_bytes(pcm, 22050, 48)
        self.assertGreater(len(mp3), 1000)
        self.assertLess(len(mp3), len(pcm) * 2 // 4)
        # an MP3 frame header or an ID3 tag
        self.assertTrue(mp3[:2] == b'\xff\xfb' or mp3[:3] == b'ID3' or mp3[0] == 0xff)


if __name__ == '__main__':
    unittest.main()
