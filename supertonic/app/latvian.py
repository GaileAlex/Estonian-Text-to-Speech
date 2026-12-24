"""Latvian text for Supertonic: sentences with their numbers, dates, times and abbreviations in words.

A Latvian number agrees with the word after it in gender and case ("5 minūtēs" is "piecās minūtēs", "5 gadu" is
"piecu gadu"), and the ending of that word tells both. Checked on 2026-12-24 with the dictionary of AiLab (Tēzaurs):
over all the forms of its 6 952 common nouns the ending gives a right form of the number in 98.3% after 2 to 9 and in
99.97% after 1, 21 and the ordinals. So there is no dictionary here, only short lists of the exceptions.
"""
import re
from collections.abc import Callable
from typing import NamedTuple

from app import text

NOM, GEN, DAT, ACC, LOC = CASES = ('nom', 'gen', 'dat', 'acc', 'loc')
MASC, FEM = 'm', 'f'
SINGULAR, PLURAL = False, True


class Form(NamedTuple):
    gender: str = MASC
    plural: bool = PLURAL
    case: str = NOM


def _cases(words: str) -> dict[str, str]:
    """The five cases of a word, in the order of CASES."""
    return dict(zip(CASES, words.split(), strict=True))


_ONE = {MASC: _cases('viens viena vienam vienu vienā'), FEM: _cases('viena vienas vienai vienu vienā')}
_THREE = {MASC: _cases('trīs triju trim trīs trijos'), FEM: _cases('trīs triju trim trīs trijās')}
# divi, četri ... deviņi
_UNIT_ENDINGS = {MASC: _cases('i u iem us os'), FEM: _cases('as u ām as ās')}
_STEMS = ('', 'vien', 'div', 'trīs', 'četr', 'piec', 'seš', 'septiņ', 'astoņ', 'deviņ')
_ORDINAL_STEMS = ('', 'pirm', 'otr', 'treš', 'ceturt', 'piekt', 'sest', 'septīt', 'astot', 'devīt')
_ORDINAL_ENDINGS = {
    (MASC, SINGULAR): _cases('ais ā ajam o ajā'), (FEM, SINGULAR): _cases('ā ās ajai o ajā'),
    (MASC, PLURAL): _cases('ie o ajiem os ajos'), (FEM, PLURAL): _cases('ās o ajām ās ajās'),
}

MAX_CARDINAL = 999_999_999
MAX_ORDINAL = 9999


class Noun(NamedTuple):
    gender: str
    singular: dict[str, str]
    plural: dict[str, str]

    def form(self, plural: bool, case: str) -> str:
        return (self.plural if plural else self.singular)[case]


def _masculine(stem: str) -> Noun:
    return Noun(MASC, _cases(f'{stem}s {stem}a {stem}am {stem}u {stem}ā'),
                _cases(f'{stem}i {stem}u {stem}iem {stem}us {stem}os'))


def _feminine(stem: str) -> Noun:
    return Noun(FEM, _cases(f'{stem}a {stem}as {stem}ai {stem}u {stem}ā'),
                _cases(f'{stem}as {stem}u {stem}ām {stem}as {stem}ās'))


def _feminine_e(stem: str, genitive: str) -> Noun:
    return Noun(FEM, _cases(f'{stem}e {stem}es {stem}ei {stem}i {stem}ē'),
                _cases(f'{stem}es {genitive} {stem}ēm {stem}es {stem}ēs'))


_THOUSAND = Noun(MASC, _cases('tūkstotis tūkstoša tūkstotim tūkstoti tūkstotī'),
                 _cases('tūkstoši tūkstošu tūkstošiem tūkstošus tūkstošos'))
_MILLION = _masculine('miljon')
_MINUTE = _feminine_e('minūt', 'minūšu')
_HOUR = _feminine('stund')
_CENT = _masculine('cent')
_EURO = Noun(MASC, dict.fromkeys(CASES, 'eiro'), dict.fromkeys(CASES, 'eiro'))


def is_plural(number: int) -> bool:
    """21 and 101 count one thing, 11 many: "divdesmit viens gads", "vienpadsmit gadi"."""
    return number % 10 != 1 or number % 100 == 11


def _below_twenty(number: int) -> str:
    """The numbers that are never inflected before a noun: desmit, vienpadsmit ... deviņpadsmit."""
    return 'desmit' if number == 10 else _STEMS[number - 10] + 'padsmit'


def _tens(tens: int) -> str:
    return ('' if tens == 1 else _STEMS[tens]) + 'desmit'


def _hundreds(hundreds: int) -> str:
    return ('' if hundreds == 1 else _STEMS[hundreds]) + 'simt'


def _unit(unit: int, gender: str, case: str) -> str:
    if unit == 1:
        return _ONE[gender][case]
    return _THREE[gender][case] if unit == 3 else _STEMS[unit] + _UNIT_ENDINGS[gender][case]


def cardinal(number: int, gender: str = MASC, case: str = NOM, alone: bool = False) -> str:
    """The number in words.

    :param alone: no word is counted by it: "simts" and "tūkstotis" then, not "simt" and "tūkstoš"
    """
    if number == 0:
        return 'nulle'
    if alone and number == 100 and case == NOM:
        return 'simts'
    if alone and number == 1000:
        return _THOUSAND.singular[case]
    words = []
    for size, noun in ((1_000_000, _MILLION), (1000, _THOUSAND)):
        count, number = divmod(number, size)
        if count == 1 and size == 1000:
            words.append('tūkstoš')
        elif count:
            words.append(f'{cardinal(count, MASC, case)} {noun.form(is_plural(count), case)}')
    hundreds, rest = divmod(number, 100)
    if hundreds:
        words.append(_hundreds(hundreds))
    if 10 <= rest < 20:
        words.append(_below_twenty(rest))
    else:
        tens, unit = divmod(rest, 10)
        if tens:
            words.append(_tens(tens))
        if unit:
            words.append(_unit(unit, gender, case))
    return ' '.join(words)


def ordinal(number: int, form: Form = Form(MASC, SINGULAR, NOM)) -> str:
    """Only the last word of an ordinal is inflected: "divi tūkstoši divdesmit septītajā"."""
    if number % 1000 == 0:
        last, stem = number, (_STEMS[number // 1000] if number > 1000 else '') + 'tūkstoš'
    elif number % 100 == 0:
        last = number % 1000
        stem = _hundreds(last // 100)
    elif 10 <= number % 100 < 20:
        last = number % 100
        stem = _below_twenty(last)
    elif number % 10 == 0:
        last = number % 100
        stem = _tens(last // 10)
    else:
        last = number % 10
        stem = _ORDINAL_STEMS[last]
    head = cardinal(number - last) + ' ' if number > last else ''
    return head + stem + _ORDINAL_ENDINGS[form.gender, form.plural][form.case]


# --- the form a number takes from the words around it

_LETTER = 'a-zāčēģīķļņšūž'
_CAPITAL = 'A-ZĀČĒĢĪĶĻŅŠŪŽ'
_NEXT_WORDS = re.compile(rf'\s+([{_LETTER}]+)(?:\s+([{_LETTER}]+))?(?:\s+([{_LETTER}]+))?')

# words that look like a noun in some case, but no number counts them
_NOT_COUNTED = frozenset("""
    un vai bet ir nav bija būs ka kā kas kad ja jo tad tas tā tie tās arī jau vēl tikai no ar par pa pie uz līdz pēc
    pirms kopš bez virs zem aiz ap starp pret es tu viņš viņa mēs jūs viņi viņas viņu viņus viņiem viņām man tev mums
    jums reiz plus mīnus komats kopā šodien vakar rīt šeit tur ļoti pēcpusdienā maksā maksāja strādā strādāja dzīvo
    dzīvoja sākas sākās beidzas beidzās dalās mācās mācījās notiek notika atrodas atradās tiekas tikās satiekas
    satikās ceļas cēlās klausās skatās brauc brauca nāk nāca iet gāja atiet pienāk ierodas ieradās gaida gaidīja
    paliek palika kļūst kļuva runā runāja""".split())
_INDECLINABLE = frozenset('eiro auto foto video kino radio metro kakao taksi loto bistro kivi avokado'.split())
# the names of the languages stand between a number and its noun: "5 latviešu valodas stundas"
_LANGUAGES = frozenset("""latviešu angļu krievu vācu igauņu somu franču spāņu ukraiņu lietuviešu itāļu poļu čehu zviedru
    norvēģu dāņu valodas""".split())
# feminine nouns that end in -s, as a masculine one does: "viena nakts"
_FEMININE_IN_S = re.compile('(?:nakts|valsts|pils|sirds|klēts|balss|uguns|krāsns|zivs|auss|acs|govs|debess|pirts|asins|'
                            'vēsts|telts|nots|dakts|kūts|smilts|cilts|pults|sāls|avs|plīts|krūts|kārts|klints|grunts|'
                            'pāksts|dzirksts|zoss)$')
# and the masculine ones that end in -a: "divi puikas"
_MASCULINE_IN_A = {'puikas': NOM, 'puikām': DAT, 'puikās': LOC}

_PLURAL_ENDINGS = (
    ('iem', MASC, DAT), ('ām', FEM, DAT), ('ēm', FEM, DAT), ('īm', FEM, DAT), ('os', MASC, LOC), ('ās', FEM, LOC),
    ('ēs', FEM, LOC), ('īs', FEM, LOC), ('as', FEM, NOM), ('es', FEM, NOM), ('is', FEM, NOM), ('us', MASC, ACC),
    ('ie', MASC, NOM), ('u', MASC, GEN), ('i', MASC, NOM),
)
_SINGULAR_ENDINGS = (
    ('am', MASC, DAT), ('im', MASC, DAT), ('um', MASC, DAT), ('ai', FEM, DAT), ('ei', FEM, DAT), ('ij', FEM, DAT),
    ('as', FEM, GEN), ('es', FEM, GEN), ('ā', MASC, LOC), ('ē', MASC, LOC), ('ī', MASC, LOC), ('ū', MASC, LOC),
    ('s', MASC, NOM), ('š', MASC, NOM), ('a', FEM, NOM), ('e', FEM, NOM), ('u', MASC, ACC), ('i', MASC, ACC),
)
# The endings of a definite adjective are those of other cases of the nouns: "5 jaunās grāmatas", "5 labākos draugus".
# The noun after it tells the case: ending of the adjective -> ending of the noun -> gender and case
_DEFINITE_PLURAL = (
    ('ās', (('ās', FEM, LOC), ('ēs', FEM, LOC), ('as', FEM, NOM), ('es', FEM, NOM), ('is', FEM, NOM))),
    ('os', (('os', MASC, LOC), ('us', MASC, ACC))),
    ('o', (('u', MASC, GEN),)),
)
_DEFINITE_SINGULAR = (
    ('ā', (('ā', FEM, LOC), ('ē', FEM, LOC), ('ī', FEM, LOC), ('a', FEM, NOM), ('e', FEM, NOM))),
    ('ās', (('as', FEM, GEN), ('es', FEM, GEN))),
    ('o', (('u', MASC, ACC), ('i', MASC, ACC))),
)


def _by_ending(word: str, endings) -> tuple[str, str] | None:
    return next(((gender, case) for ending, gender, case in endings if word.endswith(ending)), None)


def _of_noun(word: str, following: str | None, plural: bool) -> Form | None:
    """The gender and the case of the counted word, None for a word that is not counted."""
    if following and following not in _NOT_COUNTED:
        for ending, nouns in _DEFINITE_PLURAL if plural else _DEFINITE_SINGULAR:
            found = _by_ending(following, nouns) if word.endswith(ending) else None
            if found:
                return Form(found[0], plural, found[1])
    if plural and word in _MASCULINE_IN_A:
        return Form(MASC, PLURAL, _MASCULINE_IN_A[word])
    if not plural and _FEMININE_IN_S.search(word):
        return Form(FEM, SINGULAR, NOM)
    # the nouns of the reflexive verbs: "1 tikšanās"
    if not plural and word.endswith(('šanās', 'šanos')):
        return Form(FEM, SINGULAR, NOM if word.endswith('ās') else ACC)
    found = _by_ending(word, _PLURAL_ENDINGS if plural else _SINGULAR_ENDINGS)
    return Form(found[0], plural, found[1]) if found else None


_ABOUT = (r'(?:(?:apmēram|aptuveni|gandrīz|vismaz|tikai|pat|jau|vēl|vairāk nekā|mazāk nekā|ne vairāk kā|'
          r'mīnus|plus)\s+)?')
# the cases after the prepositions in the singular; in the plural every one takes the dative
_PREPOSITIONS = {
    **dict.fromkeys('no bez pie pēc pirms kopš aiz virs zem'.split(), GEN),
    **dict.fromkeys('par pret caur gar starp ap pa ar uz'.split(), ACC), 'līdz': DAT,
}
_PREPOSITION = re.compile(rf'\b({"|".join(_PREPOSITIONS)})\s+{_ABOUT}$', re.IGNORECASE)
# The verbs whose object a price, a time or a weight is: "maksā divus eiro", "ilgst vienu stundu". The last verb before
# the number in its clause decides: "maksājums ir divi eiro"
_VERB = re.compile(r'\b(?:(ir|bija|būs|nav)|maksā|maksāja|maksās|maksāt|samaksā\w*|vajag|vajadzēja|vajadzēs|ilgst|ilga|'
                   r'ilgs|sver|svēra|pērk\w*|pirk\w*|nopērk\w*|nopirk\w*|iztērē\w*|tērē\w*|ietaup\w*|saņem\w*|'
                   r'saņēm\w*|pelna|pelnu|nopeln\w*|iedod\w*|iedev\w*|aizņem|aizņēma|nobrauc\w*|noskrien|noskrēj\w*|'
                   r'pievieno\w*|gaid\w*|dzer\w*|izdzer\w*|ēd\w*|apēd\w*|paņem\w*|paņēm\w*|pasūt\w*)\b'
                   r'(?!.*\b(?:ir|bija|būs|nav|maksā|vajag|ilgst)\b)[^.!?;]*$', re.IGNORECASE)


# "45 m² liels", "2 m garš": the measure of an adjective is in the accusative
_MEASURED = re.compile(r'\s+(?:liel|gar|augst|plat|dziļ|biez|smag|ilg|tāl)(?:s|š|a|i|as|ais|ā|ie|ās)\b')


def _governed(source: str, start: int, plural: bool, end: int | None = None) -> str:
    """The case that the words around a number ask for, when its own noun does not show it (a sign, "eiro").

    :param end: where the sign ends
    """
    before = source[:start]
    preposition = _PREPOSITION.search(before)
    if preposition:
        return DAT if plural else _PREPOSITIONS[preposition.group(1).lower()]
    if end is not None and _MEASURED.match(source, end):
        return ACC
    verb = _VERB.search(before)
    return ACC if verb and not verb.group(1) else NOM


def _form(match: re.Match, number: int, start: int | None = None) -> Form | None:
    """The form of a cardinal by the words around it, None when it counts nothing."""
    plural = is_plural(number)
    following = _NEXT_WORDS.match(match.string, match.end())
    words = [word for word in following.groups() if word] if following else []
    while words and words[0] in _LANGUAGES:
        del words[0]
    if not words or words[0] in _NOT_COUNTED:
        return None
    if words[0] in _INDECLINABLE:
        return Form(MASC, plural, _governed(match.string, match.start() if start is None else start, plural))
    form = _of_noun(words[0], words[1] if len(words) > 1 else None, plural)
    if form and form.case == GEN and number >= 2000 and number % 1000 == 0:
        # the genitive is asked for by the thousands themselves: "dzīvo pieci tūkstoši cilvēku"
        return Form(MASC, plural, _governed(match.string, match.start() if start is None else start, plural))
    return form


def _ordinal_form(match: re.Match) -> Form:
    """The form of an ordinal: its noun may be in the singular or, more seldom, in the plural ("90. gados")."""
    following = _NEXT_WORDS.match(match.string, match.end())
    word = following.group(1) if following else ''
    if word in ('gadi', 'gados', 'gadus') or word.endswith(('iem', 'ām', 'ēm', 'īm', 'os', 'ēs', 'īs', 'ie')) \
            or (word.endswith('ās') and not word.endswith('šanās')):
        return _of_noun(word, following.group(2), PLURAL)
    return _of_noun(word, following.group(2) if following else None, SINGULAR) or Form(MASC, SINGULAR, NOM)


# --- the pieces of a text with digits

# 1 000 000, or the digits alone
_NUMBER = r'(?:\d{1,3}(?: \d{3})+(?!\d)|\d+)'
_DASH = r'\s?[–—-]\s?'


def _bare(digits: str) -> int:
    return int(digits.replace(' ', ''))


def _digits(digits: str) -> str:
    return ' '.join(cardinal(int(digit)) for digit in digits if digit.isdigit())


def _number(digits: str, form: Form | None) -> str:
    """A number too long to say and one that begins with a zero are read digit by digit."""
    bare = digits.replace(' ', '')
    if (len(bare) > 1 and bare[0] == '0') or int(bare) > MAX_CARDINAL:
        return _digits(bare)
    return cardinal(int(bare), form.gender, form.case) if form else cardinal(int(bare), alone=True)


# the nouns of the signs and the abbreviations that follow a number
_NOUNS = {
    '%': _masculine('procent'), '€': _EURO, 'EUR': _EURO, '$': _masculine('dolār'), '£': _feminine('mārciņ'),
    '°C': _masculine('grād'), '°': _masculine('grād'), 'km': _masculine('kilometr'), 'm': _masculine('metr'),
    'cm': _masculine('centimetr'), 'mm': _masculine('milimetr'), 'km²': _masculine('kvadrātkilometr'),
    'm²': _masculine('kvadrātmetr'), 'm2': _masculine('kvadrātmetr'), 'ha': _masculine('hektār'),
    'kg': _masculine('kilogram'), 'g': _masculine('gram'), 'l': _masculine('litr'), 'ml': _masculine('mililitr'),
    'h': _HOUR, 'st': _HOUR, 'min': _MINUTE, 'sek': _feminine_e('sekund', 'sekunžu'),
    'lpp': _feminine_e('lappus', 'lappušu'), 'gab': _masculine('gabal'), 'tūkst': _THOUSAND, 'milj': _MILLION,
}
_SPEED = 'km/h'
# the dot of an abbreviation goes, the one that ends the sentence stays
_NOUN = ('(' + '|'.join(re.escape(sign) for sign in sorted([*_NOUNS, _SPEED], key=len, reverse=True))
         + rf')(?!\w)(?:\.(?=\s+(?:[{_LETTER}€]|\d)))?')


def _with_sign(number: int, sign: str, case: str) -> str:
    """The noun of a sign after the number."""
    noun = _NOUNS['km' if sign == _SPEED else sign]
    plural = is_plural(number)
    # "nulle grādu", "simt kilometru", "divi tūkstoši kilometru", but "par simt kilometriem"
    if (number % 100 == 0 and case in (NOM, ACC)) or (number >= 2000 and number % 1000 == 0):
        case = GEN
    return noun.form(plural, case) + (' stundā' if sign == _SPEED else '')


# --- times

def _hour(hour: int, case: str) -> str:
    """"Pulksten astoņos", "no astoņiem": an hour counts nothing and is inflected as a word of its own, 10 to 20 too."""
    if case == NOM or hour == 0:
        return cardinal(hour)
    locative = case == LOC
    if 10 <= hour <= 20:
        return cardinal(hour) + ('os' if locative else 'iem')
    tens, unit = divmod(hour, 10)
    word = ('trij' if unit == 3 else _STEMS[unit]) + ('os' if locative else 'iem')
    return f'{_tens(tens)} {word}' if tens else word


def _clock(hour: str, minute: str | None, case: str) -> str:
    words = _hour(int(hour), case)
    minutes = int(minute or 0)
    if not minutes:
        return words
    if 10 <= minutes < 20 or minutes % 10 == 0:
        return f'{words} {cardinal(minutes)}'
    return f'{words} un {cardinal(minutes, FEM, case)} {_MINUTE.form(is_plural(minutes), case)}'


def _is_time(hour: str, minute: str | None) -> bool:
    return int(hour) < 24 and int(minute or 0) < 60 or (int(hour) == 24 and not int(minute or 0))


_FROM = re.compile(r'\b(?:no|līdz|pēc|pirms|kopš|ap|uz|pie|par|starp)\s+(?:pulksten\s+)?$', re.IGNORECASE)
_NOW = re.compile(r'(?:\b(?:pulkstenis|tagad)\b[^.!?]*|^\W*)$', re.IGNORECASE)


def _time_case(source: str, start: int) -> str:
    """After a preposition the dative, in "Pulkstenis ir 8.15" and for a time alone the nominative, else "at"."""
    before = source[:start]
    if _FROM.search(before):
        return DAT
    return NOM if _NOW.search(before) else LOC


def _time(match: re.Match) -> str:
    pulksten, hour, minute, end_hour, end_minute = match.groups()
    if not _is_time(hour, minute) or (end_hour and not _is_time(end_hour, end_minute)):
        return match.group()
    word = f'{pulksten} ' if pulksten else ''
    if end_hour is None:
        # "Pulksten 8." alone is a time something happens at
        case = LOC if pulksten and not match.string[:match.start()].strip() else _time_case(match.string, match.start())
        return word + _clock(hour, minute, case)
    start = '' if re.search(r'\bno\s+$', match.string[:match.start()], re.IGNORECASE) else 'no '
    return f'{start}{word.lower()}{_clock(hour, minute, DAT)} līdz {_clock(end_hour, end_minute, DAT)}'


def _time_of_day(match: re.Match) -> str:
    """"5 vakarā", "7 no rīta"; "1 dienā" is a day."""
    hour = int(match.group(1))
    if not 1 <= hour <= 12 or (hour == 1 and match.group(2) == 'dienā'):
        return match.group()
    return f'{_hour(hour, _time_case(match.string, match.start()))} {match.group(2)}'


# --- dates and ordinals

_MONTHS = tuple(_cases(words) for words in (
    'janvāris janvāra janvārim janvāri janvārī', 'februāris februāra februārim februāri februārī',
    'marts marta martam martu martā', 'aprīlis aprīļa aprīlim aprīli aprīlī', 'maijs maija maijam maiju maijā',
    'jūnijs jūnija jūnijam jūniju jūnijā', 'jūlijs jūlija jūlijam jūliju jūlijā',
    'augusts augusta augustam augustu augustā', 'septembris septembra septembrim septembri septembrī',
    'oktobris oktobra oktobrim oktobri oktobrī', 'novembris novembra novembrim novembri novembrī',
    'decembris decembra decembrim decembri decembrī'))
_MONTH_OF = {word: month for month in _MONTHS for word in month.values()}
_YEAR = _cases('gads gada gadam gadu gadā')
_CENTURY = _cases('gadsimts gadsimta gadsimtam gadsimtu gadsimtā')
_IS = re.compile(r'(?:\b(?:ir|bija|būs|datums)\s+|:\s*|^\W*)$', re.IGNORECASE)


def _when(source: str, start: int) -> str:
    """The case of a date by the words before it: a preposition, "Šodien ir", a date alone, else "on"."""
    before = source[:start]
    preposition = _PREPOSITION.search(before)
    if preposition:
        return _PREPOSITIONS[preposition.group(1).lower()]
    return NOM if _IS.search(before) else LOC


def _ends_sentence(match: re.Match) -> str:
    """The dot of an abbreviation or a date that ends the sentence ends it still."""
    return '.' if re.match(rf'["”]?\s*$|["”]?\s+["„“]?[{_CAPITAL}]', match.string[match.end():]) else ''


def _short_noun(noun: dict[str, str]) -> Callable[[re.Match], str]:
    """"2027. g.", "19. gs. beigās": the noun by its place, the ordinal then agrees with it."""
    def replace(match: re.Match) -> str:
        if re.match(rf'\s+(?:[{_LETTER}]|\d)', match.string[match.end():]):
            case = GEN
        else:
            case = _when(match.string, match.start())
        return f'{match.group(1)}. {noun[case]}{_ends_sentence(match)}'
    return replace


def _date(match: re.Match) -> str:
    """24.12.2026. as "2026. gada 24. decembrī": the ordinals become words by the rule of the ordinals."""
    day, month, year = match.groups()
    if not 1 <= int(day) <= 31 or not 1 <= int(month) <= 12:
        return match.group()
    # "Pulkstenis ir 8.05.": the last dot is that of the sentence
    if not year and re.search(r'\b(?:pulkst\w+|tagad)\b[^.!?]*$', match.string[:match.start()], re.IGNORECASE):
        return match.group()
    case = _when(match.string, match.start())
    return (f'{year}. gada ' if year else '') + f'{int(day)}. {_MONTHS[int(month) - 1][case]}{_ends_sentence(match)}'


def _is_ordinal(*numbers: str) -> bool:
    return all(1 <= int(number) <= MAX_ORDINAL for number in numbers)


def _days(match: re.Match) -> str:
    """10.–16. jūlijā: "no desmitā līdz sešpadsmitajam jūlijam", 2020.–2024. gadā the same."""
    start, end, word = match.groups()
    noun = _MONTH_OF.get(word) or (_YEAR if word == _YEAR[LOC] and len(end) == 4 else None)
    if noun is None or not _is_ordinal(start, end):
        return match.group()
    no = '' if re.search(r'\bno\s+$', match.string[:match.start()], re.IGNORECASE) else 'no '
    return (f'{no}{ordinal(int(start), Form(MASC, SINGULAR, GEN))} līdz {ordinal(int(end), Form(MASC, SINGULAR, DAT))} '
            f'{noun[DAT]}')


def _two_ordinals(match: re.Match) -> str:
    """1. un 2. klase, 1.–4. klase, no 1. līdz 4. klasei."""
    start, joint, end = match.groups()
    if not _is_ordinal(start, end):
        return match.group()
    form = _ordinal_form(match)
    first = form
    if joint == 'līdz' and re.search(r'\bno\s+$', match.string[:match.start()], re.IGNORECASE):
        first = form._replace(case=GEN)
    return f'{ordinal(int(start), first)} {joint if joint else "līdz"} {ordinal(int(end), form)}'


def _ordinal(match: re.Match) -> str:
    return ordinal(int(match.group(1)), _ordinal_form(match)) if _is_ordinal(match.group(1)) else match.group()


# --- the other numbers

def _compound(match: re.Match) -> str:
    """5-gadīgs, 3-istabu: piecgadīgs, trīsistabu."""
    number = int(match.group(1))
    if not 1 <= number <= 100:
        return match.group()
    if number == 100 or number % 10 == 0 or 10 < number < 20:
        return cardinal(number)
    tens, unit = divmod(number, 10)
    return (_tens(tens) if tens else '') + _STEMS[unit]


_PARTS = {2: ('puse', 'pusi'), 3: ('trešdaļ',), 4: ('ceturtdaļ',), 5: ('piektdaļ',), 10: ('desmitdaļ',)}


def _fraction(match: re.Match) -> str:
    top, bottom = int(match.group(1)), int(match.group(2))
    case = _governed(match.string, match.start(), is_plural(top))
    if (top, bottom) == (1, 2):
        # "apēd pusi ābola": what is halved is in the genitive after it
        return 'puse' if case == NOM and not re.match(rf'\s+[{_LETTER}]', match.string[match.end():]) else 'pusi'
    if bottom not in _PARTS or bottom == 2 or not 1 <= top < bottom:
        return f'{cardinal(top, alone=True)} dalīts ar {cardinal(bottom, case=DAT)}'
    return f'{cardinal(top, FEM, case)} {_feminine(_PARTS[bottom][0]).form(is_plural(top), case)}'


def _money(match: re.Match) -> str:
    euros, cents = _bare(match.group(1)), int(match.group(2))
    parts = []
    for count, noun in ((euros, _EURO), (cents, _CENT)):
        if count:
            plural = is_plural(count)
            case = _governed(match.string, match.start(), plural)
            parts.append(f'{cardinal(count, MASC, case)} {noun.form(plural, case)}')
    return ' un '.join(parts) or 'nulle eiro'


def _duration(match: re.Match) -> str:
    """1 h 20 min: "vienu stundu un divdesmit minūtes"."""
    parts = []
    for count, noun in ((int(match.group(1)), _HOUR), (int(match.group(2)), _MINUTE)):
        case = _governed(match.string, match.start(), is_plural(count))
        parts.append(f'{cardinal(count, FEM, case)} {noun.form(is_plural(count), case)}')
    return ' un '.join(parts)


# "Darba laiks: 9–18": the hours
_OPEN = re.compile(r'\b(?:darba laik|atvērt|darbojas|strādā|\w+dien(?:ai|ās)\b)[^.!?]*', re.IGNORECASE)


def _range(match: re.Match) -> str:
    """5–7 stundas, 5–10 %, no 2 līdz 5 dienām."""
    no, start, joint, end, sign = match.groups()
    first, last = _bare(start), _bare(end)
    if first > last and not joint.strip(' ' + chr(0x2013) + chr(0x2014) + '-') and ' ' not in joint and not sign:
        # a house and a flat: "Bērzu iela 12–5"
        return f'{no or ""}{_number(start, None)}, {_number(end, None)}'
    if joint.strip() != 'līdz' and first > last and ' ' in joint:
        return f'{no or ""}{_number(start, None)} mīnus {_number(end, None)}' + (match.group(5) or '')
    if sign:
        case = DAT if no else _governed(match.string, match.start(), is_plural(last), match.end())
        noun = _NOUNS['km' if sign == _SPEED else sign]
        form = Form(noun.gender, is_plural(last), case)
    else:
        form = _form(match, last, match.start())
        if form is None and first < last <= 24 and _OPEN.search(match.string[:match.start()]):
            return f'{no or "no "}{_hour(first, DAT)} līdz {_hour(last, DAT)}'
        if form is None and (no or _PREPOSITION.search(match.string[:match.start()])):
            form = Form(MASC, is_plural(last), DAT)
    # each number has its own case after "no": "no viena līdz pieciem"
    head = form
    if no and form:
        head = form._replace(case=DAT if is_plural(first) else GEN)
    return (f'{no or ""}{_number(start, head)} līdz {_number(end, form)}'
            + (f' {_with_sign(last, sign, form.case)}' if sign else ''))


def _plain(match: re.Match) -> str:
    whole, decimals, sign = match.groups()
    # the noun agrees with the last number said: "divi komats viens kilometrs"
    last = int(decimals) if decimals else _bare(whole)
    if sign:
        noun = _NOUNS['km' if sign == _SPEED else sign]
        case = _governed(match.string, match.start(), is_plural(last), match.end())
        form = Form(noun.gender, is_plural(last), case)
    else:
        form = _form(match, last)
        if form is None:
            preposition = _PREPOSITION.search(match.string[:match.start()])
            if preposition:
                form = Form(MASC, is_plural(last), _governed(match.string, match.start(), is_plural(last)))
    spoken = f' {_with_sign(last, sign, form.case)}' if sign else ''
    if decimals:
        # 2,5 "divi komats pieci", 3,14 "trīs komats četrpadsmit", 3,05 digit by digit
        part = _digits(decimals) if decimals[0] == '0' or len(decimals) > 2 else _number(decimals, form)
        return f'{_number(whole, Form())} komats {part}{spoken}'
    if form is None or (not sign and _bare(whole) in (100, 1000) and _next_is_not_counted(match)):
        spoken = _number(whole, None)
    else:
        spoken = _number(whole, form) + spoken
    # "2nd", "5x": letters right after the digits are a word of their own
    return spoken + (' ' if match.string[match.end():match.end() + 1].isalpha() else '')


def _next_is_not_counted(match: re.Match) -> bool:
    following = _NEXT_WORDS.match(match.string, match.end())
    return not following or following.group(1) in _NOT_COUNTED


_PHONE = r'(?:[26]\d{7}|[26]\d \d{3} \d{3}|[26]\d{3} \d{4})'
_CLOCK = r'(\d{1,2})[.:](\d{2})'

_WEEKDAYS = {'P': 'pirmdien', 'O': 'otrdien', 'T': 'trešdien', 'C': 'ceturtdien', 'Pk': 'piektdien', 'S': 'sestdien',
             'Sv': 'svētdien'}
_WEEKDAY = rf'({"|".join(sorted(_WEEKDAYS, key=len, reverse=True))})'


def _weekdays(match: re.Match) -> str:
    return f'no {_WEEKDAYS[match.group(1)]}as līdz {_WEEKDAYS[match.group(2)]}ai'


_RULES = tuple((re.compile(pattern), replacement) for pattern, replacement in (
    # P.–Pk. 9–18, P–Pk 9–18, pirmdiena–piektdiena: from day to day
    (rf'(?<!\w){_WEEKDAY}\.{_DASH}{_WEEKDAY}\.', _weekdays),
    (rf'(?<!\w){_WEEKDAY}{_DASH}{_WEEKDAY}(?=:?\s\d)', _weekdays),
    (rf'\b(\w+dien)a{_DASH}(\w+dien)a\b', r'no \1as līdz \2ai'),
    # a telephone number: +371 29 123 456, 67012345; 112 is said by its digits
    (r'(?<![\d,.])\+\d[\d -]{5,}\d', lambda match: 'plus ' + _digits(match.group())),
    (rf'(?<![\d,.])(?<!\d ){_PHONE}(?!\d| \d|,\d| ?(?:€|EUR|eiro))', lambda match: _digits(match.group())),
    (r'\b((?:[Zz]van|[Nn]umur|[Tt]ālru)\w*\s+)(11\d)(?![\d.,])',
     lambda match: match.group(1) + _digits(match.group(2))),
    (rf'\b([Pp]ulksten)\s+(\d{{1,2}})(?:[.:](\d{{2}}))?(?!\d)(?:{_DASH}(\d{{1,2}})(?:[.:](\d{{2}}))?(?!\d))?', _time),
    (rf'()(?<![\d.,:]){_CLOCK}{_DASH}{_CLOCK}(?!\d|[.,:]\d)', _time),
    (r'(?<![\d.,])(\d{1,2})\.\s?(\d{1,2})\.\s?(?:(\d{4})(?!\d)\.?)?(?!\d)(?<! )', _date),
    (rf'({_NUMBER})[.,](\d{{2}})\s?(?:€|EUR\b|eiro\b)', _money),
    (rf'()(?<![\d.,:]){_CLOCK}()()(?!\d|[.,:]\d)', lambda match: _bare_time(match)),
    (r'(?<![\d.,])(\d{1,2})\s+(no rīta|rītā|vakarā|naktī|dienā|pēcpusdienā)\b', _time_of_day),
    (r'(?<![\d.,])(\d{4})\.\s?g\.', _short_noun(_YEAR)),
    (r'(?<![\d.,])(\d{1,2})\.\s?gs\.', _short_noun(_CENTURY)),
    (rf'(?<![\d.,])(\d{{1,4}})\.{_DASH}(\d{{1,4}})\.\s+([{_LETTER}]+)', _days),
    (rf'(?<![\d.,])(\d{{1,4}})\.(?:{_DASH}|\s+(un|vai|līdz)\s+)(\d{{1,4}})\.(?=\s+[{_LETTER}])', _two_ordinals),
    (rf'(?<![\d.,])(\d{{1,4}})\.(?=\s+[{_LETTER}])', _ordinal),
    (rf'(?<![\w.,])(\d{{1,3}})-(?=[{_LETTER}])', _compound),
    (r'(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])', _fraction),
    (r'(?<![\w.,])(\d{1,2})\s?(?:h|st)\.?\s(\d{1,2})\s?min\b', _duration),
    (rf'(?<![\w.,])([Nn]o )?({_NUMBER})( līdz |{_DASH})({_NUMBER})(?![\w,.]\d|\w)(?:\s?{_NOUN})?',
     lambda match: _range(match)),
    # a letter before a number: A1, B2, the task R2.1
    (rf'(?<![\w.])([{_CAPITAL}]\d)\.(?=\d\b)', r'\1 '),
    (rf'([{_CAPITAL}{_LETTER}])(\d+)(?!\d|,\d)', lambda match: f'{match.group(1)} {_number(match.group(2), None)}'),
    (r'(?<![\w)])[-−–](?=\d)', 'mīnus '),
    (rf'({_NUMBER})(?:,(\d+))?(?:\s?{_NOUN})?', _plain),
))


def _bare_time(match: re.Match) -> str:
    _, hour, minute, _, _ = match.groups()
    return _clock(hour, minute, _time_case(match.string, match.start())) if _is_time(hour, minute) else match.group()


def _ending(words: str) -> Callable[[re.Match], str]:
    """The words of an abbreviation that may end the sentence with its own dot: "āboli u.c."."""
    return lambda match: words + _ends_sentence(match)


_ABBREVIATIONS = tuple((re.compile(pattern, re.IGNORECASE), words) for pattern, words in (
    (r'\bplkst\.', 'pulksten'),
    (r'\bpiem\.', 'piemēram'),
    (r'\bu\.\s?c\.', _ending('un citi')),
    (r'\b(?:utt\.|u\.\s?t\.\s?t\.)', _ending('un tā tālāk')),
    (r'\bu\.\s?tml\.', _ending('un tamlīdzīgi')),
    (r'\bt\.\s?i\.', 'tas ir'),
    (r'\bt\.\s?sk\.', 'tai skaitā'),
    (r'\bapm\.', 'apmēram'),
    (r'\bpa\s+tālr\.', 'pa tālruni'),
    (r'\btālr\.', 'tālrunis'),
    (r'(?<=€)\s?/\s?kg\b', ' par kilogramu'),
    (r'(?<=€)\s?/\s?l\b', ' par litru'),
    (r'(?<=€)\s?/\s?h\b', ' stundā'),
    (r'(?<=€)\s?/\s?gab\b\.?', ' par gabalu'),
    (rf'(?<![{_LETTER}])(k?m)2\b', '\\1²'),
    (r'\bnr\.(?=\s*\d)', 'numur'),
    (r'\bdz\.(?=\s*\d)', 'dzīvoklis'),
    (r'\bsk\.', 'skatīt'),
))

# between numbers or alone, once the numbers are words
_SIGNS = (
    (re.compile(r'(?<=\w)\s*[*×]\s*(?=\w)'), ' reiz '),
    (re.compile(r'\s*\+\s*'), ' plus '),
    (re.compile(r'\s*=\s*'), ' ir '),
    (re.compile(r'\s*&\s*'), ' un '),
    (re.compile(r'(?<=\w)@(?=\w)'), ' et '),
    (re.compile(r'\s*%'), ' procenti'),
    (re.compile(r'\s*€'), ' eiro'),
)
_BRACKETS = re.compile(r'[()]')
# the ones that do not break a line stand between the thousands: 1 000 000
_SPACES = re.compile('[' + chr(0xA0) + chr(0x2009) + chr(0x202F) + ']')
# NLTK has no Latvian model of the sentences. With the abbreviations and the ordinals in words a dot before a capital
# ends a sentence, but for the initial of a name: "J. Rainis"
_SENTENCE = re.compile(rf'(?<=[.!?…])(["”]?)\s+(?=["„“–—-]?\s?[{_CAPITAL}А-Я])')
# a number that begins a sentence has no capital: split here before the numbers become words
_NUMBER_FIRST = re.compile(rf'(?:(?<=[!?])|(?<=[{_LETTER}]{{4}}\.))\s+(?=\d)')
_INITIAL = re.compile(rf'(?:^|[\s."„“])(?:[{_CAPITAL}]|Dr|Prof|Sv)\.$')


def in_words(source: str) -> str:
    """The text with its numbers, dates, times, signs and abbreviations in words."""
    source = _SPACES.sub(' ', source)
    for regex, words in _ABBREVIATIONS:
        source = regex.sub(words, source)
    # a star between two numbers is a multiplication and stays, any other one is markup
    source = text.without_markup(source)
    return ' '.join(_numbers_in_words(piece) for piece in _NUMBER_FIRST.split(source))


def _numbers_in_words(source: str) -> str:
    digit_first = source[:1].isdigit()
    for regex, replacement in _RULES:
        source = regex.sub(replacement, source)
    for regex, words in _SIGNS:
        source = regex.sub(words, source)
    return source[:1].upper() + source[1:] if digit_first else source


def split(source: str) -> list[str]:
    result = []
    start = 0
    for match in _SENTENCE.finditer(source):
        if not _INITIAL.search(source[start:match.start()]):
            result.append(source[start:match.end(1)])
            start = match.end()
    return [*result, source[start:]]


def sentences(source: str, unsupported: Callable[[str], list[str]]) -> list[str]:
    """The sentences of the text, ready for Supertonic, as text.sentences gives the Estonian ones.

    The numbers become words first: the dot of an ordinal or an abbreviation ends no sentence then.
    """
    result = []
    for line in text.QUOTES.sub('"', source).splitlines():
        for sentence in split(in_words(_BRACKETS.sub(', ', line))):
            spoken = text.finished(sentence, unsupported)
            if any(char.isalnum() for char in spoken):
                # a number that begins the sentence
                result.append(spoken[0].upper() + spoken[1:])
    return result
