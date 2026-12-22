"""Estonian text for Supertonic: sentences with their numbers, dates and abbreviations in words.

Supertonic reads letters only: "kell 8.15" or "1.-3. mail" need words, in the right case. The converter of TartuNLP
(tts_preprocess_et, the front end of the old TartuNLP worker) does that with the morphology of estnltk.
"""
import logging
import re
from collections.abc import Callable

from estnltk import Text

from tts_preprocess_et.convert import convert_sentence

log = logging.getLogger(__name__)

# as the TartuNLP worker did before splitting the sentences: the tokenizers know the plain quotation mark best
QUOTES = re.compile('[«»“„”]')

# as the TartuNLP worker did before the conversion: the converter takes an apostrophe for a part of a word and
# brackets for a part of a number
_BEFORE = (
    (re.compile("[`´’']"), ''),
    (re.compile('[()]'), ', '),
)
# markup that CV left: the converter would read it aloud ("tärn", "trellid", "allkriips"); between two numbers a
# star is a multiplication and stays ("kaks korda kolm")
_MARKUP = re.compile('(\\d)?\\s*[*_#]+\\s*(\\d)?')


def without_markup(sentence: str) -> str:
    return _MARKUP.sub(lambda m: m.group(0) if m.group(1) and m.group(2)
                       else f'{m.group(1) or ""} {m.group(2) or ""}', sentence)

# after the conversion: the symbols Supertonic would read as something else or not at all. Unlike the worker, the
# punctuation and the case stay: Supertonic takes its intonation from them
_AFTER = (
    (re.compile(chr(0xAD)), ''),  # the soft hyphen
    (re.compile('[*/\\\\_|]'), ' '),
    (re.compile('[\\[\\]{}<>]'), ', '),
    (re.compile(' +([.,!?;:])'), '\\1'),
    # ", ," of the brackets
    (re.compile('([,;:]) *[,;:]+'), '\\1'),
    (re.compile('^[\\s,;:.]+'), ''),
    (re.compile('\\s+'), ' '),
)


def sentences(text: str, unsupported: Callable[[str], list[str]]) -> list[str]:
    """The sentences of the text, ready for Supertonic; the ones with nothing to say are left out.

    :param unsupported: the characters of a text that Supertonic does not know (its validate_text): Supertonic
        refuses a text with any of them
    """
    result = []
    for sentence in split(QUOTES.sub('"', text)):
        spoken = speakable(sentence, unsupported)
        if any(char.isalnum() for char in spoken):
            result.append(spoken)
    return result


def split(text: str) -> list[str]:
    """The sentences by the tokenizer of estnltk. NLTK alone, as in the worker, ends a sentence at an ordinal
    number before a dash ("Puhkus on 1.–3. | mail.": "üks kuni kolm mail") and after a quoted exclamation
    ('"Tere!" | ütles ta.')."""
    return [sentence.enclosing_text for sentence in Text(text).tag_layer(['sentences']).sentences]


def speakable(sentence: str, unsupported: Callable[[str], list[str]]) -> str:
    for regex, replacement in _BEFORE:
        sentence = regex.sub(replacement, sentence)
    sentence = without_markup(sentence)
    try:
        sentence = convert_sentence(sentence)
    except Exception:
        # the worker went on in the same way: the sentence is read with its digits
        log.warning('The converter failed on a sentence of %d chars, it stays as it is', len(sentence), exc_info=True)
    return finished(sentence, unsupported)


def finished(sentence: str, unsupported: Callable[[str], list[str]]) -> str:
    """The sentence in words without the signs and the characters Supertonic does not read."""
    for regex, replacement in _AFTER:
        sentence = regex.sub(replacement, sentence)
    for char in unsupported(sentence):
        sentence = sentence.replace(char, ' ')
    return ' '.join(sentence.split())
