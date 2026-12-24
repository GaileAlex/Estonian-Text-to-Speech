"""Unit tests, run in the image: see README "Tests"."""
import io
import threading
import unittest
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from app import finnish, latvian, main, text
from app.audio import KNEE, limited, mp3_bytes, pcm_of_wav, wav_bytes
from app.synthesizer import MAX_CHUNK_CHARS, MAX_MODEL_SPEED, MIN_MODEL_SPEED, PAUSE_SECONDS, Synthesizer, chunks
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


class FinnishNumbersTest(unittest.TestCase):

    def test_cardinals(self):
        for number, words in {
            0: 'nolla', 1: 'yksi', 10: 'kymmenen', 11: 'yksitoista', 19: 'yhdeksäntoista', 20: 'kaksikymmentä',
            21: 'kaksikymmentäyksi', 100: 'sata', 101: 'satayksi', 256: 'kaksisataaviisikymmentäkuusi', 1000: 'tuhat',
            1995: 'tuhat yhdeksänsataayhdeksänkymmentäviisi', 2026: 'kaksituhatta kaksikymmentäkuusi',
            1_000_000: 'miljoona', 2_500_000: 'kaksi miljoonaa viisisataatuhatta',
        }.items():
            self.assertEqual(words, finnish.cardinal(number))

    def test_every_part_of_a_number_is_inflected(self):
        self.assertEqual('kahdessakymmenessäviidessä', finnish.cardinal(25, finnish.INE))
        self.assertEqual('kahdestatoista', finnish.cardinal(12, finnish.ELA))
        self.assertEqual('kolmeensataan', finnish.cardinal(300, finnish.ILL))
        self.assertEqual('kahdentuhannen', finnish.cardinal(2000, finnish.GEN))
        self.assertEqual('seitsemällä', finnish.cardinal(7, finnish.ADE))

    def test_ordinals(self):
        for number, words in {
            1: 'ensimmäinen', 2: 'toinen', 3: 'kolmas', 10: 'kymmenes', 11: 'yhdestoista', 12: 'kahdestoista',
            20: 'kahdeskymmenes', 24: 'kahdeskymmenesneljäs', 31: 'kolmaskymmenesensimmäinen', 100: 'sadas',
        }.items():
            self.assertEqual(words, finnish.ordinal(number))
        self.assertEqual('kahdettatoista', finnish.ordinal(12, finnish.PART))
        self.assertEqual('viidennessä', finnish.ordinal(5, finnish.INE))


class FinnishTextTest(unittest.TestCase):

    def assertWords(self, expected, source):
        self.assertEqual(expected, finnish.sentences(source, nothing_unsupported))

    def test_number_takes_the_case_of_its_word(self):
        self.assertWords(['Minulla on viisi taloa.'], 'Minulla on 5 taloa.')
        self.assertWords(['Asuin viidessä talossa.'], 'Asuin 5 talossa.')
        self.assertWords(['Tulen kahden viikon päästä.'], 'Tulen 2 viikon päästä.')
        self.assertWords(['Bussi tulee kymmeneen minuuttiin.'], 'Bussi tulee 10 minuuttiin.')
        # a partitive that ends as an elative
        self.assertWords(['Tapasin kolme suomalaista.'], 'Tapasin 3 suomalaista.')
        self.assertWords(['Ostan yhden kirjan.'], 'Ostan 1 kirjan.')

    def test_verb_and_year_leave_the_number_alone(self):
        self.assertWords(['Vastaus on viisi ja se on oikein.'], 'Vastaus on 5 ja se on oikein.')
        self.assertWords(['Synnyin vuonna tuhat yhdeksänsataayhdeksänkymmentäviisi talossa.'],
                         'Synnyin vuonna 1995 talossa.')

    def test_times(self):
        self.assertWords(['Juna lähtee kello kahdeksan viisitoista.'], 'Juna lähtee klo 8.15.')
        self.assertWords(['Tule kello seitsemän.'], 'Tule klo 7.00.')
        self.assertWords(['Kello kahdeksan nolla viisi.'], 'Kello 8:05.')
        self.assertWords(['Kauppa on auki kello yhdeksästä seitsemääntoista.'], 'Kauppa on auki klo 9–17.')

    def test_dates(self):
        self.assertWords(['Joulu on kahdeskymmenesneljäs joulukuuta.'], 'Joulu on 24. joulukuuta.')
        self.assertWords(['Tapaamme ensimmäinen kolmatta kaksituhatta kaksikymmentäseitsemän.'],
                         'Tapaamme 1.3.2027.')
        self.assertWords(['Tulen kahdeskymmenesneljäs kahdettatoista.', 'Hyvä!'], 'Tulen 24.12. Hyvä!')
        self.assertWords(['Loma on ensimmäisestä kolmanteen toukokuuta.'], 'Loma on 1.–3. toukokuuta.')

    def test_ordinal_agrees(self):
        self.assertWords(['Asun viidennessä kerroksessa.'], 'Asun 5. kerroksessa.')
        self.assertWords(['Olen täällä toista kertaa.'], 'Olen täällä 2. kertaa.')

    def test_money_percents_and_units(self):
        self.assertWords(['Kahvi maksaa kolme euroa viisikymmentä senttiä.'], 'Kahvi maksaa 3,50 €.')
        self.assertWords(['Se maksaa kaksituhatta euroa.'], 'Se maksaa 2\N{NO-BREAK SPACE}000 €.')
        self.assertWords(['Alennus on kaksikymmentä prosenttia.'], 'Alennus on 20 %.')
        self.assertWords(['Kahdenkymmenen prosentin alennus.'], '20 %:n alennus.')
        self.assertWords(['Ulkona on miinus viisi astetta.'], 'Ulkona on -5 °C.')
        self.assertWords(['Matka on kolme pilkku viisi kilometriä.'], 'Matka on 3,5 km.')
        self.assertWords(['Matka on kolmesta viiteen kilometriä.'], 'Matka on 3–5 km.')

    def test_endings_and_compounds(self):
        self.assertWords(['Hän on kaksikymmentävuotias.'], 'Hän on 20-vuotias.')
        self.assertWords(['Nähdään viideltä.'], 'Nähdään 5:ltä.')

    def test_abbreviations_end_no_sentence(self):
        self.assertWords(['Syön hedelmiä, esimerkiksi omenoita.'], 'Syön hedelmiä, esim. omenoita.')
        self.assertWords(['Siellä oli noin sata ihmistä.'], 'Siellä oli n. 100 ihmistä.')

    def test_telephone_is_read_digit_by_digit(self):
        self.assertWords(['Soita nolla neljä nolla yksi kaksi kolme neljä viisi kuusi seitsemän.'],
                         'Soita 040 123 4567.')

    def test_sentences_are_split_and_signs_left_out(self):
        self.assertWords(['Hei!', 'Mitä kuuluu?', 'Hyvää.'], 'Hei! Mitä kuuluu?\n**Hyvää**. ***')
        self.assertWords(['Minä, kuten aina, juon kahvia.'], 'Minä (kuten aina) juon *kahvia*.')


class LatvianNumbersTest(unittest.TestCase):

    def test_cardinals(self):
        for number, words in {
            0: 'nulle', 1: 'viens', 10: 'desmit', 11: 'vienpadsmit', 19: 'deviņpadsmit', 20: 'divdesmit',
            21: 'divdesmit viens', 100: 'simt', 101: 'simt viens', 256: 'divsimt piecdesmit seši', 1000: 'tūkstoš',
            1995: 'tūkstoš deviņsimt deviņdesmit pieci', 2026: 'divi tūkstoši divdesmit seši',
            1_000_000: 'viens miljons', 2_500_000: 'divi miljoni piecsimt tūkstoši',
        }.items():
            with self.subTest(number):
                self.assertEqual(words, latvian.cardinal(number))

    def test_last_word_takes_the_gender_and_the_case(self):
        self.assertEqual('divdesmit piecās', latvian.cardinal(25, latvian.FEM, latvian.LOC))
        self.assertEqual('vienu', latvian.cardinal(1, latvian.FEM, latvian.ACC))
        self.assertEqual('trim', latvian.cardinal(3, latvian.MASC, latvian.DAT))
        self.assertEqual('divpadsmit', latvian.cardinal(12, latvian.FEM, latvian.DAT))

    def test_ordinals(self):
        for number, words in {
            1: 'pirmais', 2: 'otrais', 3: 'trešais', 10: 'desmitais', 12: 'divpadsmitais', 20: 'divdesmitais',
            24: 'divdesmit ceturtais', 31: 'trīsdesmit pirmais', 100: 'simtais',
        }.items():
            with self.subTest(number):
                self.assertEqual(words, latvian.ordinal(number))
        self.assertEqual('piektajā', latvian.ordinal(5, latvian.Form(latvian.FEM, latvian.SINGULAR, latvian.LOC)))


class LatvianTextTest(unittest.TestCase):

    def assertWords(self, expected, source):
        self.assertEqual(expected, latvian.sentences(source, nothing_unsupported))

    def test_table(self):
        """The readings of latvian.tsv: checked with the dictionary of AiLab and by a second reader, see the README."""
        rows = [line.split('\t') for line in
                (Path(__file__).parent / 'latvian.tsv').read_text(encoding='utf-8').splitlines() if '\t' in line]
        self.assertGreater(len(rows), 100)
        for source, words in rows:
            with self.subTest(source):
                self.assertEqual(words, ' '.join(latvian.sentences(source, nothing_unsupported)))

    def test_sentences_are_split(self):
        self.assertWords(['Labdien!', 'Kā jums klājas?', 'Labi.'], 'Labdien! Kā jums klājas?\n**Labi**. ***')
        self.assertWords(['Skola ir blakus.', 'Četrsimt piecdesmit eiro mēnesī.'], 'Skola ir blakus. 450 eiro mēnesī.')

    def test_dot_of_an_ordinal_or_an_abbreviation_ends_no_sentence(self):
        self.assertWords(['Tiekamies pirmajā maijā Rīgā.'], 'Tiekamies 1. maijā Rīgā.')
        self.assertWords(['Es ēdu augļus, piemēram, ābolus.'], 'Es ēdu augļus, piem., ābolus.')

    def test_text_without_numbers_stays(self):
        self.assertWords(['Šodien ļoti auksts, ģērbies silti!'], 'Šodien ļoti auksts, ģērbies silti!')

    def test_words_that_look_plural_are_left_alone(self):
        self.assertWords(['Pareizā atbilde ir pieci un tas ir labi.'], 'Pareizā atbilde ir 5 un tas ir labi.')


class LanguageTest(unittest.TestCase):
    """The language of a request picks the text in words and the language of Supertonic."""

    REQUEST = SimpleNamespace(url=SimpleNamespace(path='/api/tts'), headers={})

    def setUp(self):
        self.calls = []
        fake = SimpleNamespace(wav=lambda *call: self.calls.append(call) or b'wav')
        patcher = mock.patch.object(main, 'synthesizer', fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tts(self, language):
        return main.tts(main.TtsRequest(text='Hei!', speakerName='F5', language=language), self.REQUEST)

    def test_estonian_without_a_language(self):
        self.assertEqual(200, self.tts(None).status_code)
        self.assertEqual([('Hei!', 'F5', 1.0, 'et')], self.calls)

    def test_finnish(self):
        self.assertEqual(200, self.tts('fi').status_code)
        self.assertEqual([('Hei!', 'F5', 1.0, 'fi')], self.calls)

    def test_latvian(self):
        self.assertEqual(200, self.tts('lv').status_code)
        self.assertEqual([('Hei!', 'F5', 1.0, 'lv')], self.calls)

    def test_unknown_language(self):
        self.assertEqual(400, self.tts('xx').status_code)
        self.assertEqual([], self.calls)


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


class FakeTts:
    """Supertonic without the model: a chunk becomes 100 samples of its number, the calls are written down and the
    first one waits until the test lets it go."""
    sample_rate = 22050

    def __init__(self):
        self.calls = []
        self.started = threading.Event()
        self.go = threading.Event()

    def synthesize(self, chunk, **_):
        self.calls.append(chunk)
        if len(self.calls) == 1:
            self.started.set()
            self.go.wait(10)
        return [np.full(100, len(self.calls) / 10, dtype=np.float32)], None


class CountingPool(ThreadPoolExecutor):
    """Tells the test that a chunk is handed in."""

    def __init__(self):
        super().__init__(1)
        self.handed_in = threading.Semaphore(0)

    def submit(self, *args, **kwargs):
        future = super().submit(*args, **kwargs)
        self.handed_in.release()
        return future


class TurnsTest(unittest.TestCase):
    """One worker, as on the GPU: the texts take turns chunk by chunk."""

    LONG = ['a' * 200 + '.', 'b' * 200 + '.', 'c' * 200 + '.']

    def setUp(self):
        self.tts = FakeTts()
        self.synthesizer = Synthesizer.__new__(Synthesizer)
        self.synthesizer._tts = self.tts
        self.synthesizer.workers = 1
        self.synthesizer._pool = CountingPool()
        self.synthesizer._styles = {'F5': 'the style F5'}
        self.synthesizer._steps = 8
        self.synthesizer._rate = 22050
        self.synthesizer._gain = 1.0
        self.synthesizer._normal_speed = 1.05
        self.addCleanup(self.synthesizer._pool.shutdown)
        # the sentences as they are given, without estnltk
        patcher = mock.patch.object(text, 'sentences', lambda source, _: source.split('|'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_short_text_is_synthesized_between_the_chunks_of_a_long_one(self):
        results = {}
        long = threading.Thread(target=lambda: results.update(long=self.synthesizer.wav('|'.join(self.LONG), 'F5', 1.0)))
        short = threading.Thread(target=lambda: results.update(short=self.synthesizer.wav('Tere!', 'F5', 1.0)))
        long.start()
        self.assertTrue(self.tts.started.wait(10))
        short.start()
        # the first chunk of the long text and the short text are handed in; the first chunk is still on the worker
        self.assertTrue(self.synthesizer._pool.handed_in.acquire(timeout=10))
        self.assertTrue(self.synthesizer._pool.handed_in.acquire(timeout=10))
        self.tts.go.set()
        long.join(10)
        short.join(10)
        self.assertEqual([self.LONG[0], 'Tere!', self.LONG[1], self.LONG[2]], self.tts.calls)
        self.assertIsNotNone(results['long'])
        self.assertIsNotNone(results['short'])

    def test_chunks_are_joined_in_their_order_with_pauses(self):
        self.tts.go.set()
        wav = self.synthesizer.wav('|'.join(self.LONG), 'F5', 1.0)
        self.assertEqual(self.LONG, self.tts.calls)
        pause = np.zeros(int(PAUSE_SECONDS * 22050), dtype=np.float32)
        expected = np.concatenate([np.full(100, 0.1, dtype=np.float32), pause, np.full(100, 0.2, dtype=np.float32),
                                   pause, np.full(100, 0.3, dtype=np.float32)])
        self.assertEqual(wav_bytes(expected, 22050, 22050, 1.0), wav)

    def test_more_workers_synthesize_at_once_and_keep_the_order(self):
        self.synthesizer.workers = 2
        self.assertEqual([2, 4, 6, 8, 10], self.synthesizer._in_turns(lambda n: n * 2, [1, 2, 3, 4, 5]))
        self.assertEqual([], self.synthesizer._in_turns(lambda n: n * 2, []))

    def test_failure_of_a_chunk_is_the_failure_of_the_text(self):
        def fail(_):
            raise ValueError('a chunk')
        with self.assertRaises(ValueError):
            self.synthesizer._in_turns(fail, [1, 2, 3])


class ClipLanguageTest(unittest.TestCase):
    """The language of POST /api/clip is of all its lines, Estonian without it as in /api/tts."""

    REQUEST = SimpleNamespace(url=SimpleNamespace(path='/api/clip'))

    def setUp(self):
        self.lines = []
        self.synthesizer = Synthesizer.__new__(Synthesizer)
        self.synthesizer._rate = 22050
        self.synthesizer.wav = lambda *line: self.lines.append(line) or wav_bytes(np.zeros(2205), 22050, 22050, 1.0)
        patcher = mock.patch.object(main, 'synthesizer', self.synthesizer)
        patcher.start()
        self.addCleanup(patcher.stop)

    def clip(self, **fields):
        return main.clip(main.ClipRequest(lines=[main.ClipLine(voice='F5', text='Labdien!'),
                                                 main.ClipLine(voice='M2', text='Sveiki!')], **fields), self.REQUEST)

    def test_estonian_without_a_language(self):
        self.assertEqual(200, self.clip().status_code)
        self.assertEqual([('Labdien!', 'F5', 1.0, 'et'), ('Sveiki!', 'M2', 1.0, 'et')], self.lines)

    def test_language_of_every_line(self):
        self.assertEqual(200, self.clip(language='lv').status_code)
        self.assertEqual([('Labdien!', 'F5', 1.0, 'lv'), ('Sveiki!', 'M2', 1.0, 'lv')], self.lines)

    def test_unknown_language(self):
        response = self.clip(language='xx')
        self.assertEqual(400, response.status_code)
        self.assertIn(b"Unknown language 'xx'", response.body)
        self.assertEqual([], self.lines)


class ClipLimitsTest(unittest.TestCase):
    """POST /api/clip refuses the sizes CV never sends, before any synthesis."""

    REQUEST = SimpleNamespace(url=SimpleNamespace(path='/api/clip'))

    def setUp(self):
        self.clips = []
        fake = SimpleNamespace(clip=lambda lines, pause, kbps, language: self.clips.append(lines) or (b'mp3', 1.0))
        patcher = mock.patch.object(main, 'synthesizer', fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def clip(self, *texts):
        return main.clip(main.ClipRequest(lines=[main.ClipLine(voice='F1', text=line) for line in texts]),
                         self.REQUEST)

    def test_longest_line_and_clip_are_taken(self):
        self.assertEqual(200, self.clip('a' * main.MAX_CLIP_LINE_CHARS).status_code)
        self.assertEqual(200, self.clip(*['a' * main.MAX_CLIP_LINE_CHARS] * 4).status_code)
        self.assertEqual(2, len(self.clips))

    def test_line_above_its_size(self):
        response = self.clip('Tere!', 'a' * (main.MAX_CLIP_LINE_CHARS + 1))
        self.assertEqual(413, response.status_code)
        self.assertIn(b'a line is longer than 5000 chars', response.body)
        self.assertEqual([], self.clips)

    def test_clip_above_its_size(self):
        response = self.clip(*['a' * main.MAX_CLIP_LINE_CHARS] * 4, 'b')
        self.assertEqual(413, response.status_code)
        self.assertIn(b'the lines together are longer than 20000 chars', response.body)
        self.assertEqual([], self.clips)


if __name__ == '__main__':
    unittest.main()
