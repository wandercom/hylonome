"""Exact hero gap edits must preserve dimensions shared through layout expressions."""

import json
from urllib.parse import urlencode

from tests.content_support import content_library
from tests.m2_support import token_values
from tests.support import pointer_value, request
from tests.test_versions_assets import expected_hash


def update_hero_gap(app, library, value, version):
    response = request(app, "/languages/harbor/revise", "POST", urlencode({
        "scope": "hero", "property": "gap", "value": value,
        "expected_version": version}).encode(), "application/x-www-form-urlencoded")
    assert response["status"] in (200, 302, 303), response
    current = library.read("harbor")
    reference = current["components"]["hero"]["properties"]["gap"]
    assert (reference[1:-1], "dimension", value) in token_values(current["style"])
    return current, reference


def assert_layout_preserved(app, library, scope, pointer, template, expected, breakpoint=None):
    first, original = update_hero_gap(app, library, "12px", expected_hash(library.read("harbor")))
    expression = template.format(original)
    shared = library.json("revise-language", "harbor", "--changes", json.dumps({pointer: expression}),
                          "--reason", "Share the hero spacing", "--expected-version", expected_hash(first))
    assert shared["changed"] is True
    current, edited = update_hero_gap(app, library, "20px", shared["version"])

    args = ["--breakpoint", breakpoint] if breakpoint else []
    prop = pointer.rsplit("/", 1)[-1]
    layout = library.json("resolve", "harbor", scope, *args)["properties"][prop]
    assert "".join(layout["value"].split()) == "".join(expected.split())
    if breakpoint:
        assert layout["source"] == f"override:{scope}@{breakpoint}"
    assert library.json("resolve", "harbor", "hero")["properties"]["gap"]["value"] == "20px"
    assert edited != original
    assert (original[1:-1], "dimension", "12px") in token_values(current["style"])
    assert pointer_value(current, pointer) == expression


def test_gap_edit_preserves_page_shell_width(app, content_library):
    assert_layout_preserved(app, content_library, "page-shell", "/components/page-shell/properties/width",
                            "calc(100% - {})", "calc(100% - 12px)")


def test_gap_edit_preserves_card_media_max_width(app, content_library):
    assert_layout_preserved(app, content_library, "card.media",
                            "/components/card/slots/media/properties/max-width",
                            "calc(100% + {})", "calc(100% + 12px)")


def test_gap_edit_preserves_collection_grid_minimum(app, content_library):
    assert_layout_preserved(app, content_library, "collection.items",
                            "/components/collection/slots/items/properties/grid-template-columns",
                            "minmax({}, 1fr) 2fr", "minmax(12px, 1fr) 2fr")


def test_gap_edit_preserves_auto_fit_minimum_at_md(app, content_library):
    overrides = content_library.read("harbor")["overrides"]
    index = next(i for i, override in enumerate(overrides) if override["scope"] == "collection.items@md")
    assert_layout_preserved(app, content_library, "collection.items",
                            f"/overrides/{index}/properties/grid-template-columns",
                            "repeat(auto-fit, minmax({}, 1fr))", "repeat(auto-fit, minmax(12px, 1fr))",
                            breakpoint="md")
