"""Section mappings preserve source pointers and validate each image in context."""
import json
import random
import subprocess

import pytest

from tests.content_support import content_findings, content_library, save_content
from tests.test_content_hooks_mapping import mapping_document


def remap(library, tmp_path, sections, rules):
    mapping = mapping_document()
    mapping["sections"] = rules
    map_file, sections_file = tmp_path / "mapping.json", tmp_path / "sections.json"
    save_content(map_file, mapping)
    save_content(sections_file, sections)
    out = tmp_path / "mapped.json"
    report = library.json("map-sections", "--mapping", map_file, "--sections", sections_file,
                          "--out", out, timeout=None)
    content = json.loads(out.read_text())
    records = sections["sections"] if isinstance(sections, dict) else sections
    assert report["blocks"] == len(content["blocks"]) == len(records)
    return content, report


def assert_unmapped(report, pointers):
    # Sorting keeps duplicates visible without requiring a reporting order.
    assert sorted(item["pointer"] for item in report["unmapped"]) == sorted(pointers)
    assert all(item["reason"] == "field not mapped" for item in report["unmapped"])


def test_remap_runs_map_sections_without_a_timeout(content_library, tmp_path, monkeypatch):
    run = subprocess.run
    timeouts = []

    def record_timeout(*args, **kwargs):
        timeouts.append(kwargs.get("timeout"))
        return run(*args, **kwargs)

    # Observe the real CLI invocation without timing it or delaying the process.
    monkeypatch.setattr(subprocess, "run", record_timeout)
    sections = [{"type": "banner", "*": "Fern", "note": "Damp"}]
    rules = [{"match": {"type": "banner"}, "block": "hero", "fields": {"title": "/*"}}]
    content, report = remap(content_library, tmp_path, sections, rules)
    assert content["blocks"] == [{"type": "hero", "title": "Fern"}]
    assert report["findings"] == []
    assert_unmapped(report, ["/0/note"])
    assert timeouts == [None]


def test_ordinary_title_preserves_unread_empty_and_numeric_fields(content_library, tmp_path):
    sections = [{"type": "banner", "heading": "Dawn", "*": "", "count": 0, "delta": -3, "tags": [],
                 "active": False, "extra": None, "details": {}}]
    rules = [{"match": {"type": "banner"}, "block": "hero", "fields": {"title": "/heading"}}]
    content, report = remap(content_library, tmp_path, sections, rules)
    assert content["blocks"] == [{"type": "hero", "title": "Dawn"}]
    assert report["findings"] == []
    assert_unmapped(report, ["/0/*", "/0/count", "/0/delta", "/0/tags"])


def test_star_title_leaves_other_banner_fields_unread(content_library, tmp_path):
    sections = [{"type": "banner", "*": "Fern", "note": "Damp", "count": 3, "tags": ["Moss"],
                 "version": 2, "theme": "Green", "active": True}]
    rules = [{"match": {"type": "banner"}, "block": "hero", "fields": {"title": "/*"}}]
    content, report = remap(content_library, tmp_path, sections, rules)
    assert content["blocks"] == [{"type": "hero", "title": "Fern"}]
    assert report["findings"] == []
    assert_unmapped(report, ["/0/note", "/0/count", "/0/tags"])


def test_star_item_source_leaves_escaped_shelf_field_unread(content_library, tmp_path):
    sections = {"sections": [{"type": "shelf", "*": [{"name": "Flint"}], "a/b~": 9}]}
    rules = [{"match": {"type": "shelf"}, "block": "collection", "fields": {},
              "items": {"from": "/*", "fields": {"title": "/name"}}}]
    content, report = remap(content_library, tmp_path, sections, rules)
    assert content["blocks"] == [{"type": "collection", "items": [{"title": "Flint"}]}]
    assert report["findings"] == []
    assert_unmapped(report, ["/sections/0/a~1b~0"])


def test_pointer_to_empty_key_leaves_literal_star_unread(content_library, tmp_path):
    sections = [{"type": "banner", "": "Fern", "*": "Damp", "count": 2.5}]
    rules = [{"match": {"type": "banner"}, "block": "hero", "fields": {"title": "/"}}]
    content, report = remap(content_library, tmp_path, sections, rules)
    assert content["blocks"] == [{"type": "hero", "title": "Fern"}]
    assert report["findings"] == []
    assert_unmapped(report, ["/0/*", "/0/count"])


@pytest.mark.parametrize("seed", range(10))
def test_remapping_tracks_duplicate_tiles_after_edits(content_library, tmp_path, seed):
    rules = [
        {"match": {"type": "tile"}, "block": "cta", "fields": {"title": "/*"}},
        {"match": {"type": "tile", "variant": "wide"}, "block": "hero", "fields": {"title": "/*"}},
        {"match": {"type": "tile", "variant": "wide"}, "block": "section", "fields": {"title": "/*"}}]
    fog = {"type": "tile", "variant": "wide", "*": "Fog", "note": "Mist"}
    records = [{"type": "tile", "variant": "plain", "*": "Dew"}, fog]

    def check():
        content, report = remap(content_library, tmp_path, records, rules)
        assert content["blocks"] == [
            {"type": "hero" if row["variant"] == "wide" else "cta", "title": row["*"]} for row in records]
        assert report["findings"] == []
        assert_unmapped(report, [f"/{i}/note" for i, row in enumerate(records) if row["*"] == "Fog"])

    check()
    records.append(fog.copy())
    check()
    random.Random(seed).shuffle(records)
    check()
    fog["variant"] = "plain"
    check()


@pytest.mark.parametrize("rule", [
    {"match": {"type": "shelf"}, "block": "section", "fields": {"title": ""}},
    {"match": {"type": "shelf"}, "block": "collection", "fields": {},
     "items": {"from": "", "fields": {"title": "/name"}}}], ids=["field", "items"])
def test_empty_pointer_reads_the_whole_record_even_when_invalid(content_library, tmp_path, rule):
    sections = [{"type": "shelf", "*": "Flint", "note": "Damp", "count": 3, "tags": ["Moss"]}]
    content, report = remap(content_library, tmp_path, sections, [rule])
    # The record is an object, neither a string title nor an array of cards.
    assert content["blocks"] == [{"type": rule["block"]}]
    assert report["unmapped"] == []
    content_findings(report, tmp_path / "sections.json", sections, "/0")


def assert_decorative(media, src):
    assert media["src"] == src
    assert media.get("alt") == "", media
    assert media["decorative"] is True


def hero_media_rule(decorative_first=False):
    fields = {"title": "/heading", "media/src": "/file"}
    if decorative_first:
        fields.update({"media/decorative": "/trim", "media/alt": "/label"})
    else:
        fields.update({"media/alt": "/label", "media/decorative": "/trim"})
    return {"match": {"type": "banner"}, "block": "hero", "fields": fields}


@pytest.mark.parametrize("decorative_first", [False, True], ids=["alt-first", "decorative-first"])
def test_decorative_hero_keeps_empty_alt_in_either_order(content_library, tmp_path, decorative_first):
    sections = [{"type": "banner", "heading": "Dawn", "file": "ring.svg", "label": "", "trim": True}]
    content, report = remap(content_library, tmp_path, sections, [hero_media_rule(decorative_first)])
    hero = content["blocks"][0]
    assert hero["type"] == "hero" and hero["title"] == "Dawn"
    assert_decorative(hero["media"], "ring.svg")
    assert report["unmapped"] == []
    assert report["findings"] == []


def test_collection_alt_and_findings_follow_each_row_after_swap(content_library, tmp_path):
    rows = [{"name": "Reed", "file": "reed.png", "label": "", "trim": True},
            {"name": "Moss", "file": "moss.png", "label": "", "trim": False}]
    sections = {"sections": [{"type": "shelf", "rows": rows}]}
    rules = [{"match": {"type": "shelf"}, "block": "collection", "fields": {},
              "items": {"from": "/rows", "fields": {"title": "/name", "media/src": "/file",
                  "media/alt": "/label", "media/decorative": "/trim"}}}]

    def check(moss_index):
        content, report = remap(content_library, tmp_path, sections, rules)
        assert content["blocks"][0]["type"] == "collection"
        cards = content["blocks"][0]["items"]
        assert [card["title"] for card in cards] == [row["name"] for row in rows]
        assert_decorative(cards[1 - moss_index]["media"], "reed.png")
        moss = cards[moss_index]["media"]
        assert moss["src"] == "moss.png" and moss["decorative"] is False
        assert "alt" not in moss
        label = f"/sections/0/rows/{moss_index}/label"
        assert report["unmapped"] == []
        content_findings(report, tmp_path / "sections.json", sections, label)
        assert {f["pointer"] for f in report["findings"]} == {label}

    check(1)
    rows.reverse()
    check(0)


@pytest.mark.parametrize("plain", [None, "media", "logo"], ids=["both-decorative", "plain-media", "plain-logo"])
def test_section_media_and_site_logo_validate_empty_alt_separately(content_library, tmp_path, plain):
    sections = [{"type": "prose", "media": {"src": "paper.png", "alt": "", "decorative": True},
                 "logo": {"src": "seal.svg", "alt": "", "decorative": True}}]
    if plain:
        sections[0][plain]["decorative"] = False
    rules = [{"match": {"type": "prose"}, "block": "section", "fields": {
        "content/0/media/src": "/media/src", "content/0/media/alt": "/media/alt",
        "content/0/media/decorative": "/media/decorative", "site/logo/src": "/logo/src",
        "site/logo/alt": "/logo/alt", "site/logo/decorative": "/logo/decorative"}}]
    content, report = remap(content_library, tmp_path, sections, rules)
    assert content["blocks"][0]["type"] == "section"
    media = content["blocks"][0]["content"][0]["media"]
    logo = content["site"]["logo"]
    for name, image in (("media", media), ("logo", logo)):
        src = sections[0][name]["src"]
        if name == plain:
            assert image["src"] == src and image["decorative"] is False
            assert "alt" not in image
        else:
            assert_decorative(image, src)
    assert report["unmapped"] == []
    if plain:
        pointer = f"/0/{plain}/alt"
        content_findings(report, tmp_path / "sections.json", sections, pointer)
        assert {f["pointer"] for f in report["findings"]} == {pointer}
    else:
        assert report["findings"] == []


@pytest.mark.parametrize("flag", [{}, {"trim": 1}, {"trim": "true"}], ids=["missing", "number", "string"])
def test_empty_alt_requires_boolean_true(content_library, tmp_path, flag):
    sections = [{"type": "banner", "heading": "Dawn", "file": "ring.svg", "label": "", **flag}]
    content, report = remap(content_library, tmp_path, sections, [hero_media_rule()])
    assert content["blocks"][0]["media"] == {"src": "ring.svg"}
    assert report["unmapped"] == []
    content_findings(report, tmp_path / "sections.json", sections, "/0/label")
    if "trim" in flag:
        content_findings(report, tmp_path / "sections.json", sections, "/0/trim")


def test_decorative_media_still_rejects_nonstring_alt(content_library, tmp_path):
    sections = [{"type": "banner", "heading": "Dawn", "file": "ring.svg", "label": 17, "trim": True}]
    content, report = remap(content_library, tmp_path, sections, [hero_media_rule()])
    media = content["blocks"][0]["media"]
    assert media["src"] == "ring.svg" and media["decorative"] is True
    assert "alt" not in media
    assert report["unmapped"] == []
    content_findings(report, tmp_path / "sections.json", sections, "/0/label")
