"""Text as a person meets it on a screen, for comparing and for telling something from nothing."""
import re
import unicodedata

# What has no look of its own: Unicode's Default_Ignorable_Code_Point, control characters, and the blank Braille pattern.
# That includes the joiners and tags that merge emoji into one. Whether they do depends on the font: Unicode has a
# screen without the merged picture draw the parts (UTS #51), which is what it draws with no joiner. So two texts that
# only such a character separates can look the same to a person, and never count as different.
BLANK = re.compile('[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f'
                   '\u200b-\u200f\u202a-\u202e\u2060-\u206f\u2800\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb'
                   '\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]')


def visible(text):
    """Text as any screen draws it: nothing invisible, and any run of white space is one space."""
    return ' '.join(unicodedata.normalize('NFC', BLANK.sub('', text)).split())


def as_seen(text):
    """Text as a person tells it apart when reading: as drawn, whatever its case and width."""
    return ' '.join(unicodedata.normalize('NFKC', visible(text)).split()).casefold()


def says(value):
    """Whether this is text that a person would see something in."""
    return isinstance(value, str) and bool(visible(value))


def displayed(text):
    """Text as a page sets it: any run of white space is one space."""
    return ' '.join(text.split()) if isinstance(text, str) else text
