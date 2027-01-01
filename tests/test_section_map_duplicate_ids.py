"""Repeated block IDs are omitted and reported at the original source fields."""
from functools import partial
import json
import subprocess

from tests.content_support import content_findings, content_library, render_result, save_content
from tests.test_content_hooks_mapping import mapping_document
from tests.test_content_section_remapping import remap


def assert_id_omissions(report, sections_file, sections, pointers):
    assert sorted(f["pointer"] for f in report["findings"]) == sorted(pointers)
    for finding in report["findings"]:
        assert finding["type"] == "violation"
        assert finding["rule"] == "section-map"
        assert finding["message"].startswith("Mapped field omitted:")
        content_findings(report, sections_file, sections, finding["pointer"])


def test_duplicate_section_id_preserves_both_titles_and_content(content_library, tmp_path):
    sections = [{"type": "prose", "heading": "Ascent", "anchor": "ridge", "text": "Follow the path."},
                {"type": "prose", "heading": "Descent", "anchor": "ridge", "text": "Cross the stream."}]
    content, report = remap(content_library, tmp_path, sections, mapping_document()["sections"])
    assert content["blocks"] == [
        {"type": "section", "title": "Ascent", "id": "ridge", "content": [{"paragraph": "Follow the path."}]},
        {"type": "section", "title": "Descent", "content": [{"paragraph": "Cross the stream."}]}]
    assert report["unmapped"] == []
    assert_id_omissions(report, tmp_path / "sections.json", sections, ["/1/anchor"])


def test_duplicate_across_block_types_uses_escaped_source_pointer(content_library, tmp_path):
    sections = {"sections": [{"type": "banner", "heading": "Daybreak", "slug": "open"},
                             {"type": "prompt", "heading": "Explore", "meta": {"link/id": "open"}}]}
    # The hero comes first in the source even though the CTA rule comes first.
    rules = [
        {"match": {"type": "prompt"}, "block": "cta", "fields": {"id": "/meta/link~1id", "title": "/heading"}},
        {"match": {"type": "banner"}, "block": "hero", "fields": {"id": "/slug", "title": "/heading"}}]
    content, report = remap(content_library, tmp_path, sections, rules)
    assert content["blocks"] == [{"type": "hero", "title": "Daybreak", "id": "open"},
                                 {"type": "cta", "title": "Explore"}]
    assert report["unmapped"] == []
    assert_id_omissions(report, tmp_path / "sections.json", sections, ["/sections/1/meta/link~1id"])


def test_case_sensitive_ids_report_each_later_duplicate(content_library, tmp_path):
    sections = [{"type": "prose", "heading": "East", "anchor": "reed"},
                {"type": "prose", "heading": "West", "anchor": "Reed"},
                {"type": "prose", "heading": "North", "anchor": "reed"},
                {"type": "prose", "heading": "South", "anchor": "reed"}]
    content, report = remap(content_library, tmp_path, sections, mapping_document()["sections"])
    assert content["blocks"] == [{"type": "section", "title": "East", "id": "reed"},
                                 {"type": "section", "title": "West", "id": "Reed"},
                                 {"type": "section", "title": "North"},
                                 {"type": "section", "title": "South"}]
    assert report["unmapped"] == []
    assert_id_omissions(report, tmp_path / "sections.json", sections, ["/2/anchor", "/3/anchor"])


def test_unmatched_record_preserves_source_index_and_valid_output(content_library, tmp_path, monkeypatch):
    run = subprocess.run
    timeouts = []

    def record_timeout(*args, **kwargs):
        timeouts.append(kwargs.get("timeout"))
        return run(*args, **kwargs)

    # Observe both real CLI calls without timing them.
    monkeypatch.setattr(subprocess, "run", record_timeout)
    sections = [{"type": "unknown", "variant": "aside", "anchor": "grove"},
                {"type": "prose", "heading": "Birch", "anchor": "grove"},
                {"type": "prose", "heading": "Maple", "anchor": "grove"}]
    # Call the CLI directly because remap assumes every record matches a rule.
    map_file, sections_file = tmp_path / "mapping.json", tmp_path / "sections.json"
    save_content(map_file, mapping_document())
    save_content(sections_file, sections)
    out = tmp_path / "mapped.json"
    report = content_library.json("map-sections", "--mapping", map_file, "--sections", sections_file,
                                  "--out", out, code=0, timeout=None)
    assert timeouts == [None]
    assert report["blocks"] == 2
    assert report["unmapped"] == [
        {"pointer": "/0", "type": "unknown", "variant": "aside", "reason": "no matching rule"}]
    content = json.loads(out.read_text())
    assert content["blocks"] == [{"type": "section", "title": "Birch", "id": "grove"},
                                 {"type": "section", "title": "Maple"}]
    assert_id_omissions(report, sections_file, sections, ["/2/anchor"])
    # render_result uses the library's CLI default and has no timeout parameter.
    monkeypatch.setattr(content_library, "cli", partial(content_library.cli, timeout=None))
    render_result(content_library, out, tmp_path / "page")
    assert timeouts == [None, None]
