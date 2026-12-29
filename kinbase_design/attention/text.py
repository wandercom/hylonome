"""Text as a person meets it on a screen, for comparing and for telling something from nothing."""
import re
import unicodedata

# What a screen leaves out: Unicode's Default_Ignorable_Code_Point, control characters, and the blank Braille pattern.
BLANK = ('[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f'
         '\u202a-\u202e\u2060-\u206f\u2800\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb\U0001bca0-\U0001bca3'
         '\U0001d173-\U0001d17a\U000e0000-\U000e0fff]')
STYLE = re.compile('[\ufe00-\ufe0f]')  # Asks for a color or a plain drawing of one symbol, which a platform may ignore.
# Two of them change what is drawn: a joiner between emoji, or letters that join, and the tags that make one flag of another.
JOINED = '[\u0600-\u0dff\u1000-\u109f\u1780-\u18af\u2190-\u2bff\U0001f000-\U0001faff]'
UNSEEN = re.compile(f'(?<={JOINED})([\u200c\u200d])[\u200c\u200d]*(?={JOINED})'
                    f'|(\U0001f3f4[\U000e0020-\U000e007e]+\U000e007f)|{BLANK}')


def visible(text):
    """Text as a screen draws it: nothing invisible, and any run of white space is one space."""
    return ' '.join(UNSEEN.sub(r'\1\2', STYLE.sub('', unicodedata.normalize('NFC', text))).split())


def as_seen(text):
    """Text as a person tells it apart when reading: as drawn, whatever its case and width."""
    return ' '.join(unicodedata.normalize('NFKC', visible(text)).split()).casefold()


def says(value):
    """Whether this is text that a person would see something in."""
    return isinstance(value, str) and bool(visible(value))


def displayed(text):
    """Text as a page sets it: any run of white space is one space."""
    return ' '.join(text.split()) if isinstance(text, str) else text
