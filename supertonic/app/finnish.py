"""Finnish text for Supertonic: sentences with their numbers, dates, times and abbreviations in words.

The converter of the Estonian texts (tts_preprocess_et) knows Estonian only. A Finnish number is read in the case of
the word after it ("5 talossa" is "viidessä talossa", "5 taloa" is "viisi taloa"), and an ending alone does not tell the
case ("suomalaista" is a partitive, "talosta" an elative), so the cases of the word come from Voikko, the Finnish
morphology of LibreOffice.
"""
import re
import threading
from collections.abc import Callable
from functools import lru_cache

from nltk.tokenize import sent_tokenize

from app import text

NOM, GEN, PART, INE, ELA, ILL, ADE, ABL, ALL, ESS, TRA = CASES = (
    'nom', 'gen', 'part', 'ine', 'ela', 'ill', 'ade', 'abl', 'all', 'ess', 'tra')

# the names of the cases in the analyses of Voikko
_VOIKKO_CASES = {
    'nimento': NOM, 'omanto': GEN, 'osanto': PART, 'sisaolento': INE, 'sisaeronto': ELA, 'sisatulento': ILL,
    'ulkoolento': ADE, 'ulkoeronto': ABL, 'ulkotulento': ALL, 'olento': ESS, 'tulento': TRA,
}
# the words a number agrees with; a verb ("5 on") has no case, a place name after a number is not counted by it
_COUNTED = {'nimisana', 'laatusana', 'nimisana_laatusana', 'lukusana', 'asemosana'}
# postpositions: the number before them is in the genitive ("5 jälkeen" is "viiden jälkeen")
_AFTER_GENITIVE = {'kanssa', 'jälkeen'}


def _forms(nominative: str, weak: str, strong: str, partitive: str, illative: str) -> dict[str, str]:
    """The singular cases of a word from its two stems (yksi: yhde-, yhte-)."""
    a = 'a' if re.search('[aou]', nominative) else 'ä'
    return {NOM: nominative, GEN: weak + 'n', PART: partitive, INE: f'{weak}ss{a}', ELA: f'{weak}st{a}',
            ILL: illative, ADE: f'{weak}ll{a}', ABL: f'{weak}lt{a}', ALL: weak + 'lle', ESS: f'{strong}n{a}',
            TRA: weak + 'ksi'}


_UNITS = (
    _forms('nolla', 'nolla', 'nolla', 'nollaa', 'nollaan'),
    _forms('yksi', 'yhde', 'yhte', 'yhtä', 'yhteen'),
    _forms('kaksi', 'kahde', 'kahte', 'kahta', 'kahteen'),
    _forms('kolme', 'kolme', 'kolme', 'kolmea', 'kolmeen'),
    _forms('neljä', 'neljä', 'neljä', 'neljää', 'neljään'),
    _forms('viisi', 'viide', 'viite', 'viittä', 'viiteen'),
    _forms('kuusi', 'kuude', 'kuute', 'kuutta', 'kuuteen'),
    _forms('seitsemän', 'seitsemä', 'seitsemä', 'seitsemää', 'seitsemään'),
    _forms('kahdeksan', 'kahdeksa', 'kahdeksa', 'kahdeksaa', 'kahdeksaan'),
    _forms('yhdeksän', 'yhdeksä', 'yhdeksä', 'yhdeksää', 'yhdeksään'),
)
_TEN = _forms('kymmenen', 'kymmene', 'kymmene', 'kymmentä', 'kymmeneen')
_HUNDRED = _forms('sata', 'sada', 'sata', 'sataa', 'sataan')
_THOUSAND = _forms('tuhat', 'tuhanne', 'tuhante', 'tuhatta', 'tuhanteen')
_MILLION = _forms('miljoona', 'miljoona', 'miljoona', 'miljoonaa', 'miljoonaan')


def _ordinal_forms(nominative: str) -> dict[str, str]:
    """viides: viidenne-, viidente-, viidettä, viidenteen."""
    stem = nominative[:-1]
    partitive = stem + ('tta' if re.search('[aou]', nominative) else 'ttä')
    return _forms(nominative, stem + 'nne', stem + 'nte', partitive, stem + 'nteen')


_FIRST = _forms('ensimmäinen', 'ensimmäise', 'ensimmäise', 'ensimmäistä', 'ensimmäiseen')
_SECOND = _forms('toinen', 'toise', 'toise', 'toista', 'toiseen')
# inside a compound: yhdestoista, kahdeskymmenes
_ORDINAL_UNITS = (None, *(_ordinal_forms(word) for word in (
    'yhdes', 'kahdes', 'kolmas', 'neljäs', 'viides', 'kuudes', 'seitsemäs', 'kahdeksas', 'yhdeksäs')))
_ORDINAL_TEN = _ordinal_forms('kymmenes')
_ORDINAL_HUNDRED = _ordinal_forms('sadas')

MAX_CARDINAL = 999_999_999
MAX_ORDINAL = 199


def _counted(count: int, noun: dict[str, str], case: str) -> str:
    """kaksikymmentä, kahdessakymmenessä; one alone is the noun itself: sata, tuhat."""
    if count == 1:
        return noun[case]
    return _below_thousand(count, case) + noun[PART if case == NOM else case]


def _below_thousand(number: int, case: str) -> str:
    hundreds, rest = divmod(number, 100)
    word = _counted(hundreds, _HUNDRED, case) if hundreds else ''
    if 10 < rest < 20:
        return word + _UNITS[rest - 10][case] + 'toista'
    tens, unit = divmod(rest, 10)
    if tens:
        word += _counted(tens, _TEN, case)
    if unit:
        word += _UNITS[unit][case]
    return word


def cardinal(number: int, case: str = NOM) -> str:
    """The number in words in the case; the thousands are a word of their own, which reads the same."""
    if number == 0:
        return _UNITS[0][case]
    millions, rest = divmod(number, 1_000_000)
    thousands, rest = divmod(rest, 1000)
    words = []
    if millions:
        words.append(_MILLION[case] if millions == 1
                     else f'{cardinal(millions, case)} {_MILLION[PART if case == NOM else case]}')
    if thousands:
        words.append(_counted(thousands, _THOUSAND, case))
    if rest:
        words.append(_below_thousand(rest, case))
    return ' '.join(words)


def ordinal(number: int, case: str = NOM) -> str:
    if number == 100:
        return _ORDINAL_HUNDRED[case]
    if number > 100:
        # only the end of a long ordinal is inflected in speech: satakahdeskymmenes
        return _HUNDRED[NOM] + ordinal(number - 100, case)
    if 10 < number < 20:
        return _ORDINAL_UNITS[number - 10][case] + 'toista'
    tens, unit = divmod(number, 10)
    word = ''
    if tens:
        word = (_ORDINAL_UNITS[tens][case] if tens > 1 else '') + _ORDINAL_TEN[case]
    if unit:
        word += {1: _FIRST, 2: _SECOND}.get(unit, _ORDINAL_UNITS[unit])[case]
    return word


_voikko_lock = threading.Lock()


@lru_cache(maxsize=1)
def _voikko():
    from libvoikko import Voikko
    return Voikko('fi')


@lru_cache(maxsize=10_000)
def cases(word: str) -> frozenset[str]:
    """The cases the word may be in, none for a verb, an adverb or a word Voikko does not know."""
    # a handle of Voikko serves one thread at a time
    with _voikko_lock:
        analyses = _voikko().analyze(word)
    return frozenset(_VOIKKO_CASES[analysis['SIJAMUOTO']] for analysis in analyses
                     if analysis.get('CLASS') in _COUNTED and analysis.get('SIJAMUOTO') in _VOIKKO_CASES)


_NEXT_WORD = re.compile(r'\s+([a-zåäöšž]+(?:-[a-zåäöšž]+)*)')
_NOT_COUNTING = re.compile(r'\b(?:vuonna|vuoden|vuodesta|vuoteen|vuosi|vuosina|kello)\s+$', re.IGNORECASE)


def _case_after(match: re.Match, agrees_in_partitive: bool = False) -> str:
    """The case of a number by the word after it: a nominative or a partitive ("viisi taloa") asks for none.

    :param agrees_in_partitive: the number is an adjective of its word, as one and the ordinals: "yhtä kirjaa",
        "viidettä kertaa"
    """
    if _NOT_COUNTING.search(match.string[:match.start()]):
        return NOM
    following = _NEXT_WORD.match(match.string, match.end())
    if not following:
        return NOM
    word = following.group(1)
    if word in _AFTER_GENITIVE:
        return GEN
    found = cases(word)
    # the day of a month: "viides joulukuuta"
    if agrees_in_partitive and found == {PART} and not word.endswith('kuuta'):
        return PART
    if not found or NOM in found or PART in found:
        return NOM
    return GEN if GEN in found else next(case for case in CASES if case in found)


# 1 000 000, or the digits alone
_NUMBER = r'(?:\d{1,3}(?: \d{3})+(?!\d)|\d+)'
_DASH = r'\s?[–—-]\s?'


def _bare(digits: str) -> str:
    return digits.replace(' ', '')


def _digits(digits: str) -> str:
    return ' '.join(_UNITS[int(digit)][NOM] for digit in digits if digit.isdigit())


def _number(digits: str, case: str = NOM) -> str:
    """A number too long to say and one that begins with a zero are read digit by digit."""
    bare = _bare(digits)
    if (len(bare) > 1 and bare[0] == '0') or int(bare) > MAX_CARDINAL:
        return _digits(bare)
    return cardinal(int(bare), case)


# the endings written after a colon: "5:n", "10:ssä", "20 %:n"
_ENDINGS = (
    (re.compile('n|den|nen'), GEN), (re.compile('ss[aä]'), INE), (re.compile('st[aä]'), ELA),
    (re.compile('ll[aä]'), ADE), (re.compile('lt[aä]'), ABL), (re.compile('lle'), ALL), (re.compile('n[aä]'), ESS),
    (re.compile('ksi'), TRA), (re.compile('t{0,2}[aä]'), PART), (re.compile('t?een|seen|[aä]?[aä]n|hin|iin'), ILL),
)


def _case_of(ending: str) -> str | None:
    return next((case for regex, case in _ENDINGS if regex.fullmatch(ending.lower())), None)


# the nouns of the signs and the abbreviations that follow a number
_NOUNS = {
    '%': _forms('prosentti', 'prosenti', 'prosentti', 'prosenttia', 'prosenttiin'),
    '€': _forms('euro', 'euro', 'euro', 'euroa', 'euroon'),
    '$': _forms('dollari', 'dollari', 'dollari', 'dollaria', 'dollariin'),
    '£': _forms('punta', 'punna', 'punta', 'puntaa', 'puntaan'),
    '°C': _forms('aste', 'astee', 'astee', 'astetta', 'asteeseen'),
    '°': _forms('aste', 'astee', 'astee', 'astetta', 'asteeseen'),
    'km': _forms('kilometri', 'kilometri', 'kilometri', 'kilometriä', 'kilometriin'),
    'm': _forms('metri', 'metri', 'metri', 'metriä', 'metriin'),
    'cm': _forms('senttimetri', 'senttimetri', 'senttimetri', 'senttimetriä', 'senttimetriin'),
    'mm': _forms('millimetri', 'millimetri', 'millimetri', 'millimetriä', 'millimetriin'),
    'kg': _forms('kilogramma', 'kilogramma', 'kilogramma', 'kilogrammaa', 'kilogrammaan'),
    'g': _forms('gramma', 'gramma', 'gramma', 'grammaa', 'grammaan'),
    'l': _forms('litra', 'litra', 'litra', 'litraa', 'litraan'),
    'dl': _forms('desilitra', 'desilitra', 'desilitra', 'desilitraa', 'desilitraan'),
    'h': _forms('tunti', 'tunni', 'tunti', 'tuntia', 'tuntiin'),
    'min': _forms('minuutti', 'minuuti', 'minuutti', 'minuuttia', 'minuuttiin'),
    'kpl': _forms('kappale', 'kappalee', 'kappalee', 'kappaletta', 'kappaleeseen'),
}
_SPEED = 'km/h'
_NOUN = '(?:' + '|'.join(re.escape(sign) for sign in sorted([*_NOUNS, _SPEED], key=len, reverse=True)) + ')'

_ABBREVIATIONS = tuple((re.compile(pattern, flags), words) for pattern, words, flags in (
    (r'\besim\.', 'esimerkiksi', re.IGNORECASE),
    (r'\bmm\.', 'muun muassa', 0),
    (r'\bjne\.', 'ja niin edelleen', 0),
    (r'\byms\.', 'ynnä muuta sellaista', 0),
    (r'\bym\.', 'ynnä muuta', 0),
    (r'\btms\.', 'tai muuta sellaista', 0),
    (r'\bns\.', 'niin sanottu', 0),
    (r'\bks\.', 'katso', re.IGNORECASE),
    (r'\bpuh\.', 'puhelin', re.IGNORECASE),
    (r'\bnro\b\.?', 'numero', re.IGNORECASE),
    (r'\bn\.(?=\s*\d)', 'noin', 0),
    (r'\bv\.(?=\s*\d{4}\b)', 'vuonna', 0),
    (r'\bklo\b\.?', 'kello', re.IGNORECASE),
))


def _clock(hour: str, minute: str | None, case: str = NOM) -> str:
    words = cardinal(int(hour), case)
    if minute and int(minute):
        words += (' nolla ' if minute[0] == '0' else ' ') + cardinal(int(minute))
    return words


def _is_time(hour: str, minute: str | None) -> bool:
    return int(hour) <= 24 and (minute is None or int(minute) < 60)


def _kello(match: re.Match) -> str:
    kello, hour, minute, end_hour, end_minute = match.groups()
    if not _is_time(hour, minute) or (end_hour and not _is_time(end_hour, end_minute)):
        return match.group()
    if end_hour is None:
        return f'{kello} {_clock(hour, minute)}'
    # klo 9-17: "yhdeksästä seitsemääntoista"
    return f'{kello} {_clock(hour, minute, ELA)} {_clock(end_hour, end_minute, ILL)}'


def _bare_time(match: re.Match) -> str:
    return _clock(*match.groups()) if _is_time(*match.groups()) else match.group()


def _date(match: re.Match) -> str:
    day, month, year = match.groups()
    if not 1 <= int(day) <= 31 or not 1 <= int(month) <= 12:
        return match.group()
    words = f'{ordinal(int(day))} {ordinal(int(month), PART)}'
    if year:
        return f'{words} {cardinal(int(year))}'
    # the dot of a date that ends the sentence ends it still
    ends = re.match(r'\s*$|\s+[A-ZÅÄÖ]', match.string[match.end():])
    return words + ('.' if ends else '')


def _ordinal(match: re.Match) -> str:
    number = int(match.group(1))
    return ordinal(number, _case_after(match, True)) if 1 <= number <= MAX_ORDINAL else match.group()


def _ordinal_range(match: re.Match) -> str:
    start, end = int(match.group(1)), int(match.group(2))
    if not (1 <= start <= MAX_ORDINAL and 1 <= end <= MAX_ORDINAL):
        return match.group()
    return f'{ordinal(start, ELA)} {ordinal(end, ILL)}'


def _with_ending(match: re.Match) -> str:
    digits, sign, ending = match.groups()
    if ending == 's' and not sign and 1 <= int(_bare(digits)) <= MAX_ORDINAL:
        return ordinal(int(_bare(digits)))
    case = _case_of(ending)
    if case is None:
        return match.group()
    return _number(digits, case) + (f' {_NOUNS[sign][case]}' if sign else '')


def _fraction(match: re.Match) -> str:
    top, bottom = int(match.group(1)), int(match.group(2))
    return 'puoli' if (top, bottom) == (1, 2) else f'{cardinal(top)} kautta {cardinal(bottom)}'


def _money(match: re.Match) -> str:
    euros, cents = int(_bare(match.group(1))), int(match.group(2))
    words = f'{cardinal(euros)} {_NOUNS["€"][NOM if euros == 1 else PART]}'
    return words + (f' {cardinal(cents)} {"sentti" if cents == 1 else "senttiä"}' if cents else '')


def _noun(sign: str, case: str) -> str:
    return f'{_NOUNS["km"][case]} tunnissa' if sign == _SPEED else _NOUNS[sign][case]


def _range(match: re.Match) -> str:
    start, end, sign = match.groups()
    return f'{_number(start, ELA)} {_number(end, ILL)}' + (f' {_noun(sign, PART)}' if sign else '')


def _plain(match: re.Match) -> str:
    whole, decimals, sign = match.groups()
    if decimals:
        # 3,5 "kolme pilkku viisi", 3,14 "kolme pilkku neljätoista", 3,05 digit by digit
        part = _digits(decimals) if decimals[0] == '0' or len(decimals) > 2 else cardinal(int(decimals))
        return f'{_number(whole)} pilkku {part}' + (f' {_noun(sign, PART)}' if sign else '')
    one = int(_bare(whole)) == 1
    if sign:
        return f'{_number(whole)} {_noun(sign, NOM if one else PART)}'
    year = len(whole) == 4 and 1000 <= int(_bare(whole)) <= 2100
    return _number(whole, NOM if year else _case_after(match, one))


_RULES = tuple((re.compile(pattern), replacement) for pattern, replacement in (
    # a telephone number: 040 123 4567, +358 40 123 4567
    (r'(?<![\d,.])\+\d[\d -]{5,}\d', lambda match: 'plus ' + _digits(match.group())),
    (r'(?<![\d,.])0\d[\d -]{5,}\d', lambda match: _digits(match.group())),
    (r'\b([Kk]ello)\s+(\d{1,2})(?:[.:](\d{2}))?(?!\d)(?:' + _DASH + r'(\d{1,2})(?:[.:](\d{2}))?(?!\d))?', _kello),
    (r'(?<![\d.,])(\d{1,2})\.\s?(\d{1,2})\.(?:\s?(\d{4})(?!\d))?', _date),
    (r'(?<![\d.,:])(\d{1,2})[.:](\d{2})(?!\d|[.,:]\d)', _bare_time),
    (r'(?<![\d.,])(\d{1,3})\.' + _DASH + r'(\d{1,3})\.(?=\s+[a-zåäö])', _ordinal_range),
    (r'(?<![\d.,])(\d{1,3})\.(?=\s+[a-zåäö])', _ordinal),
    # a word made of a number: 20-vuotias, 1990-luvulla
    (r'(?<![\w.,])(\d+)-(?=[a-zåäö])', lambda match: _number(match.group(1))),
    (r'(' + _NUMBER + r')(?:\s?(%|€|\$|£))?:([a-zåäö]{1,4})\b', _with_ending),
    (r'(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])', _fraction),
    (r'(' + _NUMBER + r'),(\d{2})\s?(?:€|euroa\b)', _money),
    (r'(?<![\w.,])(' + _NUMBER + r')' + _DASH + r'(' + _NUMBER + r')(?![\w,])(?:\s?(' + _NOUN + r')(?!\w))?', _range),
    # a letter before a number: A1, B2
    (r'([A-Za-zÅÄÖåäö])(?=\d)', r'\1 '),
    (r'(?<![\w)])[-−](?=\d)', 'miinus '),
    (r'(' + _NUMBER + r')(?:,(\d+))?(?:\s?(' + _NOUN + r')(?!\w))?', _plain),
))

# between numbers or alone, once the numbers are words
_SIGNS = (
    (re.compile(r'(?<=\w)\s*[*×]\s*(?=\w)'), ' kertaa '),
    (re.compile(r'\s*\+\s*'), ' plus '),
    (re.compile(r'\s*=\s*'), ' on yhtä kuin '),
    (re.compile(r'\s*&\s*'), ' ja '),
    (re.compile(r'(?<=\w)@(?=\w)'), ' ät '),
    (re.compile(r'\s*%'), ' prosenttia'),
    (re.compile(r'\s*€'), ' euroa'),
)
_BRACKETS = re.compile(r'[()]')
# the ones that do not break a line stand between the thousands: 1 000 000
_SPACES = re.compile('[' + chr(0xA0) + chr(0x2009) + chr(0x202F) + ']')


def in_words(source: str) -> str:
    """The text with its numbers, dates, times, signs and abbreviations in words."""
    source = _SPACES.sub(' ', source)
    for regex, words in _ABBREVIATIONS:
        source = regex.sub(words, source)
    # a star between two numbers is a multiplication and stays, any other one is markup
    source = text.without_markup(source)
    for regex, replacement in _RULES:
        source = regex.sub(replacement, source)
    for regex, words in _SIGNS:
        source = regex.sub(words, source)
    return source


def sentences(source: str, unsupported: Callable[[str], list[str]]) -> list[str]:
    """The sentences of the text, ready for Supertonic, as text.sentences gives the Estonian ones.

    The numbers become words first: the dot of an ordinal or an abbreviation ends no sentence then.
    """
    result = []
    for line in text.QUOTES.sub('"', source).splitlines():
        for sentence in sent_tokenize(in_words(_BRACKETS.sub(', ', line)), language='finnish'):
            spoken = text.finished(sentence, unsupported)
            if any(char.isalnum() for char in spoken):
                # a number that begins the sentence
                result.append(spoken[0].upper() + spoken[1:])
    return result
