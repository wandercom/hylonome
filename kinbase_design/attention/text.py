"""Text as a person meets it on a screen, for comparing and for telling something from nothing."""
import re
import unicodedata

# Unicode's Default_Ignorable_Code_Point, which a screen leaves out, and the blank Braille pattern.
BLANK = re.compile('[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f'
                   '\u2800\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufff8\U0001bca0-\U0001bca3\U0001d173-\U0001d17a'
                   '\U000e0000-\U000e0fff]')


def as_seen(text):
    """Text as a person tells it apart on a screen: no invisible characters, one space, no case."""
    plain = BLANK.sub('', unicodedata.normalize('NFKC', text))
    plain = ''.join(c for c in plain if c.isspace() or unicodedata.category(c) not in ('Cc', 'Cf'))
    return ' '.join(plain.split()).casefold()


def says(value):
    """Whether this is text that a person would see something in."""
    return isinstance(value, str) and bool(as_seen(value))


def displayed(text):
    """Text as a page sets it: any run of white space is one space."""
    return ' '.join(text.split()) if isinstance(text, str) else text
