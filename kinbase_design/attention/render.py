"""Draw one feed as plain text and as a page. Level, place and answer come from the contract."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from jinja2 import Environment
from . import contract as contracts
from .feed import assess, ordered, read
from ..storage import parse_json

DRAWN, REPORT = ('index.html', 'feed.txt'), 'report.json'
MARKER, MARKER_SCHEMA = '.attention-render.json', 'kinbase-attention-render/1'


def groups(contract, feed):
    """Places in contract order; inside each, items in the one shared order."""
    places = {level['id']: level['place'] for level in contract['levels']}
    placed = ordered(contract, feed)
    return [(name, place, [(level, item) for level, item in placed if places[level] == name])
            for name, place in contract['places'].items()]


def open_asks(contract, feed):
    return {item['id']: item for _, item in ordered(contract, feed) if item.get('ask') and item['ask']['state'] == 'open'}


def named(asks):
    """What to call each ask in plain text, which has no links: its work, then its number in the list when there are several."""
    return {id: item['work'] + (f' ({number} of {len(asks)})' if len(asks) > 1 else '')
            for number, (id, item) in enumerate(asks.items(), 1)}


def answer_text(answer):
    if answer['form'] == 'act':
        labels = [answer['open'], answer['done']]
    elif answer['form'] == 'words':
        return f"{answer['why']}\n   {answer['prompt']} ____ [{answer['submit']}]"
    else:
        labels = [option['label'] for option in answer['options']]
    return '  '.join(f'[{label}]' for label in labels)


def plain_text(contract, feed):
    """The whole design with only emoji, words and order."""
    markers, lines = {level['id']: level['marker'] for level in contract['levels']}, []
    asks, record = open_asks(contract, feed), contracts.home(contract, 'record')
    names, needs = named(asks), contract['places'][contracts.home(contract, 'now')]['title']
    for name, place, items in groups(contract, feed):
        lines += [place['title'].upper(), '']
        if not items and place['empty']:
            lines += [place['empty'], '']
        for level, item in items:
            marker, ask = markers[level], item.get('ask')
            mark = f"{marker['plain']} {marker['word']} · " if marker else ''
            lines.append(f"{mark}{names.get(item['id'], item['work'])}: {ask['outcome'] if ask and ask['state'] != 'open' else item['statement']}")
            if ask and ask['state'] == 'open':
                if ask.get('loss'):
                    lines.append(f"   If it waits: {ask['loss']['what']} ({ask['loss']['by']})")
                lines.append('   ' + answer_text(ask['answer']))
            lines.append('')
        if name == record:
            for work in feed['work']:
                lines.append(work['title'])
                for step in work['steps']:
                    done = '✓ ' if step['state'] == 'done' else ''
                    lines.append(f"   {contract['steps'][step['owner']]['plain']} {done}{step['text']}")
                    if step.get('ask') in asks:
                        lines.append(f"     Answer in {needs}, under {names[step['ask']]}")
                lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


PAGE = '''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Attention</title>
<style>
:root{color-scheme:light dark;--page:{{ light[1]|drawn }};--card:{{ light[0]|drawn }};--ink:#1b1b1f;--soft:#55555f;--line:#c9c9d1;
{% for level in marked %}--{{ level.id }}:{{ level.marker.light|drawn }};{% endfor %}}
@media (prefers-color-scheme:dark){:root{--page:{{ dark[0]|drawn }};--card:{{ dark[1]|drawn }};--ink:#f2f2f4;--soft:#b9b9c2;--line:#4a4a52;
{% for level in marked %}--{{ level.id }}:{{ level.marker.dark|drawn }};{% endfor %}}}
*{box-sizing:border-box}
body{margin:0;overflow-wrap:anywhere;background:var(--page);color:var(--ink);font:1rem/1.5 system-ui,sans-serif}
main{max-width:44rem;margin:auto;padding:1.5rem 1rem 4rem}
section{margin-block-end:2.5rem}
h2{font-size:1.25rem;margin:0 0 .75rem}
h3{font-size:1rem;margin:0}
p{margin:.25rem 0}
article{background:var(--card);border:1px solid var(--line);border-radius:.5rem;padding:.875rem 1rem;margin-block-end:.75rem}
.mark{display:inline-flex;align-items:center;gap:.4rem;font-weight:700;color:var(--level)}
.mark svg{width:1rem;height:1rem;fill:currentColor;flex:none}
.mark.fill{background:var(--level);color:var(--card);border-radius:.25rem;padding:.05rem .5rem}
.soft,.quiet{color:var(--soft)}
.answer{display:flex;flex-wrap:wrap;gap:.5rem;margin-block-start:.75rem;align-items:center}
button,input[type=text]{font:inherit;color:inherit;background:var(--card);border:1px solid var(--soft);border-radius:.375rem;padding:.5rem .875rem;min-height:2.75rem;min-width:0;max-width:100%}
label{display:inline-flex;gap:.5rem;align-items:center;min-height:2.75rem;margin-inline-end:.5rem}
label.field{flex:1 1 100%;flex-direction:column;align-items:stretch}
:focus-visible{outline:3px solid var(--ink);outline-offset:2px}
ul{list-style:none;padding:0;margin:.5rem 0 0}
li{padding:.25rem 0}
a{color:inherit}
li.person{border-inline-start:4px solid var(--ink);padding-inline-start:.625rem;font-weight:700}
li.done{color:var(--soft)}
</style>
</head>
<body><main>
{% for name, place, items in groups %}
<section aria-labelledby="place-{{ name }}" data-attention-place="{{ name }}">
<h2 id="place-{{ name }}">{{ place.title }}</h2>
{% if not items and place.empty %}<p class="soft">{{ place.empty }}</p>{% endif %}
{% for level, item in items %}{% set marker = markers[level] %}{% set ask = item.ask %}{% set open = ask and ask.state == 'open' %}
<article id="item-{{ item.id }}" data-attention-level="{{ level }}">
<h3>{% if marker %}<span class="mark{{ ' fill' if marker.fill }}" style="--level:var(--{{ level }})"><svg viewBox="0 0 16 16" aria-hidden="true">{{ shapes[marker.shape]|safe }}</svg>{{ marker.word }}</span> {% endif %}{{ item.work }}</h3>
<p>{{ ask.outcome if ask and not open else item.statement }}</p>
{% if open %}{% if ask.loss %}<p class="soft">If it waits: {{ ask.loss.what }} (<time datetime="{{ ask.loss.by }}">{{ ask.loss.by }}</time>)</p>{% endif %}
{% set answer = ask.answer %}{% if answer.form == 'words' %}<p class="soft" id="why-{{ item.id }}">{{ answer.why }}</p>{% endif %}
<div class="answer">
{% if answer.form == 'choose' %}{% for option in answer.options %}<button type="button">{{ option.label }}</button>{% endfor %}
{% elif answer.form == 'words' %}<label class="field">{{ answer.prompt }}<input type="text" aria-describedby="why-{{ item.id }}"></label><button type="button">{{ answer.submit }}</button>
{% else %}<button type="button">{{ answer.open }}</button><button type="button">{{ answer.done }}</button>{% endif %}
</div>{% endif %}
</article>
{% endfor %}
{% if name == record %}{% for work in feed.work %}<article><h3>{{ work.title }}</h3><ul>
{% for step in work.steps %}<li class="{{ step.owner }} {{ step.state }}">{% if steps[step.owner].word %}{{ steps[step.owner].word }}: {% endif %}{% if step.state == 'done' %}✓ {% endif %}{% if step.ask in asks %}<a href="#item-{{ step.ask|urlencode }}">{{ step.text }}</a>{% else %}{{ step.text }}{% endif %}</li>
{% endfor %}</ul></article>{% endfor %}{% endif %}
</section>
{% endfor %}
</main></body>
</html>
'''


def page(contract, feed):
    environment = Environment(autoescape=True, trim_blocks=True)
    environment.filters['drawn'] = contracts.drawn
    return environment.from_string(PAGE).render(
        groups=groups(contract, feed), feed=feed, record=contracts.home(contract, 'record'), asks=open_asks(contract, feed), shapes=contracts.SHAPES, steps=contract['steps'],
        markers={level['id']: level['marker'] for level in contract['levels']},
        marked=[level for level in contract['levels'] if level['marker']],
        light=contract['surfaces']['light'], dark=contract['surfaces']['dark'])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def marked(files):
    """The marker's bytes, given the checksum of each file that a run wrote."""
    return json.dumps({'schema': MARKER_SCHEMA, 'files': files}, indent=2).encode() + b'\n'


def earlier_files(out, source):
    """What an earlier run left in out, in the order to remove it. Anything else stops the run.

    The marker vouches for the other files, and only while each still has the bytes it lists. A marker
    that no run could have written vouches for nothing, itself included.
    """
    present = [out/name for name in (REPORT, *DRAWN, MARKER) if (out/name).is_symlink() or (out/name).exists()]
    try:
        data = (out/MARKER).read_bytes()
        files = dict(parse_json(data)['files'])
        ours = data == marked(files) and files.keys() in ({REPORT}, {REPORT, *DRAWN}) and all(re.fullmatch('[0-9a-f]{64}', checksum) for checksum in files.values())
        known = files if ours else {}
    except (OSError, ValueError, KeyError, TypeError):
        known = {}
    for path in present:
        own = known and path.is_file() and not path.is_symlink() and (
            path.name == MARKER or known.get(path.name) == digest(path.read_bytes()))
        if not own or source.exists() and path.samefile(source):
            raise ValueError(f'{path} was not written by an earlier render, was edited since, or is the feed itself. '
                             'Nothing was changed. Move it, or choose another --out.')
    return present


def publish(out, files):
    """Put the files in place, report last, so a report never speaks for a file that isn't there.

    All bytes are written aside first. The marker is placed before the rest: a run that is cut short
    leaves no report, and only files that the next run knows as its own.
    """
    with tempfile.TemporaryDirectory(dir=out, prefix='.attention-') as aside:
        ready = {MARKER: marked({name: digest(data) for name, data in files.items()}), **files}
        for name, data in ready.items():
            (Path(aside)/name).write_bytes(data)
        for name in ready:
            os.replace(Path(aside)/name, out/name)


@contextmanager
def alone(out):
    """One run at a time in this folder, so its page and its report always come from one feed."""
    try:
        import fcntl
    except ImportError:
        raise OSError('render needs file locks that this system does not have; contract and check work without them') from None
    out.mkdir(parents=True, exist_ok=True)
    folder = os.open(out, os.O_RDONLY)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX)
        yield
    finally:
        os.close(folder)


def render(library, path, out, version='v1'):
    """Write index.html, feed.txt and report.json. A rejected feed leaves only its report.

    The last run's own files go first. Whatever stops this one after that, no page is left that shows
    an ask as current. A file that this command didn't write is never replaced or removed.
    """
    path, out = Path(path), Path(out)
    with alone(out):
        for earlier in earlier_files(out, path):
            earlier.unlink()
        contract, feed = contracts.load(library, version), read(path)
        report = assess(contract, feed, path.name)
        drawn = dict(zip(DRAWN, (page(contract, feed).encode(), plain_text(contract, feed).encode()))) if report['accepted'] else {}
        report = {**report, 'built': bool(drawn), 'files': [*drawn, REPORT]}
        publish(out, {**drawn, REPORT: (json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()})
    return report
