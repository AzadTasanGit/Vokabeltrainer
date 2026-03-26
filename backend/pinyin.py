"""Convert tone-number pinyin to tone-mark pinyin and flat ASCII."""
import unicodedata
import re

TONE_MAP = {
    'a': ['ā', 'á', 'ǎ', 'à', 'a'],
    'e': ['ē', 'é', 'ě', 'è', 'e'],
    'i': ['ī', 'í', 'ǐ', 'ì', 'i'],
    'o': ['ō', 'ó', 'ǒ', 'ò', 'o'],
    'u': ['ū', 'ú', 'ǔ', 'ù', 'u'],
    'ü': ['ǖ', 'ǘ', 'ǚ', 'ǜ', 'ü'],
}

VOWELS = set('aeiouü')


def _replace_first(s, old, new):
    idx = s.find(old)
    if idx == -1:
        return s
    return s[:idx] + new + s[idx + len(old):]


def _replace_last_vowel(syllable, tone_idx):
    for i in range(len(syllable) - 1, -1, -1):
        c = syllable[i]
        if c in TONE_MAP:
            return syllable[:i] + TONE_MAP[c][tone_idx] + syllable[i + 1:]
    return syllable


def convert_syllable(syllable):
    """Convert a single pinyin syllable with tone number to tone marks.

    e.g. 'han4' -> 'hàn', 'lu:4' -> 'lǜ', 'ma5' -> 'ma'
    """
    syllable = syllable.lower()

    # Extract trailing tone digit
    if syllable and syllable[-1].isdigit():
        tone = int(syllable[-1])
        base = syllable[:-1]
    else:
        tone = 5
        base = syllable

    # Replace u: or v with ü
    base = base.replace('u:', 'ü').replace('v', 'ü')

    # Neutral tone: no mark
    if tone == 5:
        return base

    tone_idx = tone - 1  # 0-based index

    # Rule 1: a or e always gets the mark
    for v in ('a', 'e'):
        if v in base:
            return _replace_first(base, v, TONE_MAP[v][tone_idx])

    # Rule 2: 'ou' -> mark the 'o'
    if 'ou' in base:
        return _replace_first(base, 'o', TONE_MAP['o'][tone_idx])

    # Rule 3: last vowel gets the mark
    return _replace_last_vowel(base, tone_idx)


def convert_pinyin(pinyin_raw):
    """Convert a full pinyin string (space-separated syllables) to tone marks.

    e.g. 'han4 zi4' -> 'hànzì'
    """
    syllables = pinyin_raw.strip().split()
    converted = [convert_syllable(s) for s in syllables]
    return ''.join(converted)


def strip_diacritics(text):
    """Remove tone diacritics, returning flat ASCII-compatible pinyin."""
    nfd = unicodedata.normalize('NFD', text)
    return ''.join(c for c in nfd if unicodedata.category(c) != 'Mn')


def pinyin_to_flat(pinyin_marks):
    """Convert tone-mark pinyin to flat pinyin for search."""
    flat = strip_diacritics(pinyin_marks)
    # Restore ü -> u (already stripped mark), keep it readable
    flat = flat.replace('ü', 'u')
    return flat.lower()
