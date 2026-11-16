"""The voices: the preset styles of Supertonic 3, which CV sends since 2026-11-16, and the names of the TartuNLP
voices it sent before (pages opened before the switch)."""

STYLES = ('F1', 'F2', 'F3', 'F4', 'F5', 'M1', 'M2', 'M3', 'M4', 'M5')

# Agreed with the owner on 2026-11-14 after the A/B listening: the women of TartuNLP get the female styles, the men
# the male ones; the two favourites, F5 and M2, replace the default voice (kylli) and the most used male one
# (albert). F2 is left out, tambet shares M2 with albert: Supertonic has five styles of each kind, TartuNLP had
# four women and six men.
LEGACY_VOICES = {
    'kylli': 'F5',
    'mari': 'F1',
    'liivika': 'F3',
    'vesta': 'F4',
    'albert': 'M2',
    'meelis': 'M1',
    'kalev': 'M5',
    'indrek': 'M4',
    'peeter': 'M3',
    'tambet': 'M2',
}


def style_of(speaker: str) -> str | None:
    """The style for a speaker name of the request: an old TartuNLP name or a style itself, in any case.

    :return: None for an unknown name
    """
    name = speaker.strip().lower()
    if name in LEGACY_VOICES:
        return LEGACY_VOICES[name]
    style = name.upper()
    return style if style in STYLES else None
