"""Inferred uses that break a mapping get a private copy; a person's use is reported (B20, B21).

Written by the Coder beside the implementation. The facts come from a stand-in for
Kinbase's status answer, not from real authority resolution.
"""

import json
from pathlib import Path
import shutil

import pytest

from kinbase_design import kinbase, meaning
from kinbase_design.artifacts import import_bytes
from kinbase_design.ingest import save_draft
from kinbase_design.language.resolver import Resolver
from kinbase_design.meaning import graph, language as meaning_language
from kinbase_design.vocabulary import load, slot_map

VOCABULARY = Path(__file__).resolve().parents[1] / "library" / "vocabulary"
SHEET = """:root { --font-body: "Work Sans", sans-serif; --text-size-body: 16px; --text-size-title: 32px;
--line-height-body: 1.5; --text-default: #111111; --text-danger: #cc0000; --bg-base: #ffffff; %s }"""
STAND_IN = "/roles/media/neutral/font-size"


class Site:
    def __init__(self, root, source, kind="css"):
        self.library, self.workspace = root / "library", root / "workspace"
        self.workspace.mkdir(parents=True)
        shutil.copytree(VOCABULARY, self.library / "vocabulary")
        self.vocabulary = load(self.library)
        artifact = import_bytes(self.workspace, source.encode(), "sheet." + kind, kind)
        found = graph.discover(self.workspace, self.vocabulary, "site", [artifact])
        self.mappings = {item["subject"]: item["meaning"] for item in found["mappings"] if item["meaning"]}
        self.folder = self.workspace / "drafts" / "trial"
        self.language = self.library / "languages" / "trial" / "working.json"

    def certify(self, monkeypatch, without=()):
        mappings = {subject: meant for subject, meant in self.mappings.items() if subject not in without}
        fact = {"kind": "standards", "scope": "brand", "key": "design/brand", "state": "current", "fixed": True,
                "current": {"fact_id": "fact-1"}, "mappings": {"site": mappings}}
        monkeypatch.setattr(kinbase, "status", lambda library: {"connected": True, "reason": None, "facts": [fact]})
        graph.sync(self.library, self.workspace, self.vocabulary, "site")

    def draft(self):
        meaning.draft(self.library, self.workspace, "site", "trial")
        save_draft(self.library, self.workspace, "trial")

    def apply(self):
        return meaning.apply(self.library, self.workspace, "site", "trial")

    def save(self):
        save_draft(self.library, self.workspace, "trial")

    def read(self, name):
        return json.loads((self.folder / (name + ".json")).read_text())

    def broken(self):
        result = meaning.check(self.library, self.workspace, "trial", "site")
        found = [f for f in result["findings"] if f["rule"] == "meaning-contract"]
        assert result["accepted"] == (not any(f["type"] == "violation" for f in found))
        return {f["pointer"]: f["type"] for f in found}


@pytest.fixture
def site(tmp_path, monkeypatch):
    site = Site(tmp_path, SHEET % "")
    site.certify(monkeypatch)
    site.draft()
    return site


def at(document, path):
    for part in path.split("/")[1:]:
        document = document[part]
    return document


def put(path, pointer, value):
    document = json.loads(path.read_text())
    *parents, key = pointer.split("/")[1:]
    at(document, "".join("/" + part for part in parents))[key] = value
    path.write_text(json.dumps(document))


def resolved(document, vocabulary):
    resolver = Resolver(document, vocabulary)
    return {(scope, state): {name: value["value"] for name, value in resolver.resolve(scope, state)["properties"].items()}
            for construct, contract in vocabulary["constructs"].items()
            for scope in (construct, *(construct + "." + slot for slot in slot_map(contract))) for state in contract["states"]}


def test_a_certified_draft_is_accepted_and_resolves_as_before(tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        # The same draft as it was before copies, for its values and its violations.
        patch.setattr(meaning_language, "stand_ins", lambda *args: {})
        plain = Site(tmp_path / "plain", SHEET % "")
        plain.certify(patch)
        plain.draft()
        assert STAND_IN in plain.broken()
        # The only family is placed in every role on purpose.
        assert not any(pointer.endswith("/font-family") for pointer in plain.broken())
    site = Site(tmp_path / "copies", SHEET % "")
    site.certify(monkeypatch)
    site.draft()
    assert site.broken() == {}
    working = site.read("working")
    assert sorted((copy["$type"], copy["$value"]) for copy in working["style"]["stand-in"].values()) == [
        ("dimension", "16px"), ("number", 1.5)]
    assert list(working["style"]["stand-in"]) == ["v1", "v2"]
    assert site.read("state")["meaning"]["stand_in"] == "stand-in"
    assert "kinbase" not in json.dumps(site.read("provenance")[STAND_IN])
    assert resolved(working, site.vocabulary) == resolved(plain.read("working"), plain.vocabulary)


def test_apply_twice_is_stable_and_a_withdrawal_drops_its_copy(site, monkeypatch):
    first = (site.folder / "working.json").read_bytes()
    site.apply()
    assert (site.folder / "working.json").read_bytes() == first
    graph.choose(site.workspace, site.vocabulary, "site", "css.text-size-body", "Reviewer", gap="Not for body text")
    site.certify(monkeypatch, without=["css.text-size-body"])
    site.apply()
    working = site.read("working")
    assert at(working, STAND_IN) == "{css.text-size-body}"
    assert [copy["$value"] for copy in working["style"]["stand-in"].values()] == [1.5]
    graph.choose(site.workspace, site.vocabulary, "site", "css.line-height-body", "Reviewer", gap="Not for body text")
    site.certify(monkeypatch, without=["css.text-size-body", "css.line-height-body"])
    site.apply()
    assert "stand-in" not in site.read("working")["style"] and "stand_in" not in site.read("state")["meaning"]
    assert not any("stand-in" in pointer for pointer in site.read("provenance"))


@pytest.mark.parametrize("filename", ["state.json", "working.json", "provenance.json"])
def test_an_interrupted_apply_leaves_no_trace_of_a_withdrawn_copy(tmp_path, monkeypatch, filename):
    site = Site(tmp_path, SHEET % "")
    site.certify(monkeypatch, without=site.mappings)
    for subject in site.mappings:
        graph.choose(site.workspace, site.vocabulary, "site", subject, "Reviewer", gap="Not reviewed")
    site.draft()
    before = (site.folder / "working.json").read_bytes()
    site.certify(monkeypatch)
    writes = {"working.json": "write_draft"}.get(filename, "write_document")
    write = getattr(meaning_language, writes)

    def cut(path, *args):
        if filename == "working.json" or Path(path).name == filename:
            raise KeyboardInterrupt
        return write(path, *args)
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(meaning_language, writes, cut)
        site.apply()
    site.certify(monkeypatch, without=site.mappings)
    site.apply()
    assert (site.folder / "working.json").read_bytes() == before


@pytest.mark.parametrize("pointer, reference", [
    ("/roles/body/muted/color", "{css.text-danger}"),
    (STAND_IN, "{css.text-size-body}"),
    ("/roles/body/neutral/line-height", "{css.text-size-title}"),
])
def test_a_use_that_a_person_wrote_is_still_a_violation(site, pointer, reference):
    put(site.language, pointer, reference)
    assert site.broken() == {pointer: "violation"}


@pytest.mark.parametrize("record", [
    {"kind": "chosen", "choice": "question/candidate"}, {"kind": "source", "artifact": "artifact-1", "location": ""}])
def test_apply_keeps_a_use_that_was_chosen_or_supplied_after_a_copy(site, record):
    assert at(site.read("working"), STAND_IN).startswith("{stand-in.")
    put(site.folder / "working.json", STAND_IN, "{css.text-size-body}")
    provenance = site.read("provenance")
    provenance[STAND_IN] = record
    (site.folder / "provenance.json").write_text(json.dumps(provenance))
    for _ in range(2):
        site.apply()
        assert at(site.read("working"), STAND_IN) == "{css.text-size-body}"
        assert site.read("provenance")[STAND_IN] == record
    site.save()
    assert site.broken() == {STAND_IN: "violation"}


CHOSEN = {"kind": "chosen", "choice": "question/candidate"}
SUPPLIED = {"kind": "source", "artifact": "artifact-1", "location": ""}


def settle(site, pointer, reference, record, at=None):
    """Record a value as a person's choice or a source's, in the place of whatever the last apply recorded."""
    put(site.folder / "working.json", pointer, reference)
    provenance = site.read("provenance")
    provenance.pop(pointer, None)
    provenance[at or pointer] = record
    (site.folder / "provenance.json").write_text(json.dumps(provenance))


@pytest.fixture
def copied(tmp_path, monkeypatch):
    """A draft whose media size is a private copy, with a size that is not yet mapped to media and a plain one."""
    site = Site(tmp_path, SHEET % "--text-size-media: 20px; --plain-size: 21px;")
    for subject in ("css.text-size-media", "css.plain-size"):
        graph.choose(site.workspace, site.vocabulary, "site", subject, "Reviewer", gap="Not reviewed")
        del site.mappings[subject]
    site.certify(monkeypatch)
    site.draft()
    assert at(site.read("working"), STAND_IN).startswith("{stand-in.")
    return site


def map_media_size(site, monkeypatch):
    site.mappings["css.text-size-media"] = {"property": "font-size", "role": "media"}
    site.certify(monkeypatch)


@pytest.mark.parametrize("applied", [False, True], ids=["mapped-first", "applied-first"])
@pytest.mark.parametrize("reference, record, above", [
    ("{css.text-size-title}", CHOSEN, None), ("{css.plain-size}", CHOSEN, "/roles/media/neutral"), ("{css.plain-size}", SUPPLIED, None),
], ids=["chosen", "chosen-above", "supplied"])
def test_a_new_mapping_keeps_a_copied_treatment_that_was_settled_since(copied, monkeypatch, applied, reference, record, above):
    settle(copied, STAND_IN, reference, record, above)
    if applied:
        copied.apply()  # The choice leaves the baseline before the mapping arrives.
    map_media_size(copied, monkeypatch)
    for _ in range(2):
        result = copied.apply()
        assert at(copied.read("working"), STAND_IN) == reference
        assert STAND_IN not in {item["pointer"] for item in result["meaning"]["placed"]}
        provenance = copied.read("provenance")
        assert provenance.get(STAND_IN, provenance.get(above)) == record
    # The treatments that nobody settled take the new mapping.
    assert at(copied.read("working"), "/roles/media/muted/font-size") == "{css.text-size-media}"
    copied.save()
    assert copied.broken() == {STAND_IN: "violation"}


def test_a_new_mapping_replaces_a_copy_and_an_earlier_placement(copied, monkeypatch):
    map_media_size(copied, monkeypatch)
    copied.apply()
    assert at(copied.read("working"), STAND_IN) == "{css.text-size-media}"
    del copied.mappings["css.text-size-media"]
    copied.mappings["css.plain-size"] = {"property": "font-size", "role": "media"}
    copied.certify(monkeypatch)
    copied.apply()
    assert at(copied.read("working"), STAND_IN) == "{css.plain-size}"
    copied.save()
    assert copied.broken() == {}


def test_a_choice_over_an_earlier_placement_is_kept_and_reported(copied, monkeypatch):
    map_media_size(copied, monkeypatch)
    copied.apply()
    # Advice against the chosen token's own mapping must not hide the certified one.
    graph.choose(copied.workspace, copied.vocabulary, "site", "css.plain-size", "Reviewer",
                 meaning={"property": "font-size", "role": "title"})
    settle(copied, STAND_IN, "{css.plain-size}", CHOSEN)
    copied.apply()
    assert at(copied.read("working"), STAND_IN) == "{css.plain-size}"
    copied.save()
    found = [f for f in meaning.check(copied.library, copied.workspace, "trial", "site")["findings"]
             if f["rule"] == "meaning-contract" and f["pointer"] == STAND_IN]
    assert [(f["type"], f["message"].split()[0]) for f in found] == [
        ("coverage", "css.plain-size"), ("violation", "css.text-size-media")]


def test_a_mapping_that_only_stands_in_is_not_broken_by_a_choice(copied):
    # No mapping names a muted text colour or a title family, so a choice there breaks none.
    document = copied.read("working")
    document["style"]["mine"] = {"quiet": {"$type": "color", "$value": "#555555"},
                                 "serif": {"$type": "fontFamily", "$value": ["Georgia", "serif"]}}
    (copied.folder / "working.json").write_text(json.dumps(document))
    choices = {"/roles/body/muted/color": "{mine.quiet}", "/roles/title/neutral/font-family": "{mine.serif}"}
    for pointer, reference in choices.items():
        settle(copied, pointer, reference, CHOSEN)
    copied.apply()
    assert {pointer: at(copied.read("working"), pointer) for pointer in choices} == choices
    copied.save()
    assert copied.broken() == {}


def test_two_families_are_held_to_their_roles(tmp_path, monkeypatch):
    site = Site(tmp_path, SHEET % '--font-title: "Fixture Serif", serif;')
    site.certify(monkeypatch)
    site.draft()
    assert site.broken() == {}
    put(site.language, "/roles/title/neutral/font-family", "{css.font-body}")
    assert site.broken() == {"/roles/title/neutral/font-family": "violation"}


def test_the_sources_own_stand_in_group_is_kept(tmp_path, monkeypatch):
    own = {"v1": {"$type": "color", "$value": "#123456"}}
    site = Site(tmp_path, json.dumps({
        "stand-in": own, "stand-in-2": {"v1": {"$type": "number", "$value": 7}},
        "text": {"$type": "color", "default": {"$value": "#111111"}},
        "bg": {"$type": "color", "base": {"$value": "#ffffff"}},
        "font": {"body": {"$type": "fontFamily", "$value": ["Work Sans", "sans-serif"]}},
        "text-size": {"$type": "dimension", "scale": {"$value": "16px"}, "body": {"$value": "{text-size.scale}"}},
    }), "dtcg")
    site.certify(monkeypatch, without=["text-size.scale"])
    site.draft()
    style = site.read("working")["style"]
    assert style["stand-in"] == own and style["stand-in-2"] == {"v1": {"$type": "number", "$value": 7}}
    assert site.read("state")["meaning"]["stand_in"] == "stand-in-3"
    # An alias is followed to its value, so the copy carries no mapping with it.
    assert all(not str(copy["$value"]).startswith("{") for copy in style["stand-in-3"].values())
    site.apply()
    assert site.read("working")["style"] == style
    assert "violation" not in site.broken().values()
