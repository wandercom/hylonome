"""B21: compound token uses cite the authored member and its resolved treatment."""

import pytest

from tests.composition_support import language_for_content, scope_properties
from tests.m1_support import token
from tests.test_m5_meaning import meaning


@pytest.fixture
def mist(library, language):
    language["id"], language["name"] = "mist", "Mist"
    document = language_for_content(library, language)
    token(document, "space", "trim", "dimension", "12px")
    return document


def impact(library, document, path):
    library.write(document)
    library.validate(document["id"])
    answer = meaning(library, "impact", path, "--language", document["id"])
    entry, = answer["languages"]
    assert entry["language"] == "mist"
    assert entry["file"] == "languages/mist/working.json"
    return entry


def assert_treatment(library, entry, scope, prop, pointer, via, expected, *options):
    value = library.json("resolve", entry["language"], scope, *options)["properties"][prop]["value"]
    # Grid resolution normalizes whitespace after commas. Impact must match the resolver exactly.
    assert "".join(value.split()) == "".join(expected.split())
    uses = [(use["pointer"], use["via"]) for use in entry["uses"] if use["property"] == prop]
    assert uses == [(pointer, via)]
    moved = [(item["scope"], item["source"], item["value"]) for item in entry["resolved"]
             if item["property"] == prop]
    assert moved == [(scope, pointer, value)]


def test_relative_width_names_the_page_shell_member(library, mist):
    scope_properties(mist, "page-shell")["width"] = "calc(100% - {space.trim})"
    entry = impact(library, mist, "space.trim")
    assert_treatment(library, entry, "page-shell", "width", "/components/page-shell/properties/width",
                     "space.trim", "calc(100% - 12px)")


def test_relative_max_width_names_the_alias_in_the_breakpoint_override(library, mist):
    token(mist, "space", "rim", "dimension", "{space.trim}")
    mist["overrides"] = [{"scope": "card.media@md", "reason": "Extend media across the inset",
                          "properties": {"max-width": "calc(100% + {space.rim})"}}]
    entry = impact(library, mist, "space.trim")
    assert {"token": "space.rim", "pointer": "/style/space/rim/$value"} in entry["dependents"]
    assert_treatment(library, entry, "card.media", "max-width", "/overrides/0/properties/max-width",
                     "space.rim", "calc(100% + 12px)", "--breakpoint", "md")


def test_overridden_width_is_authored_but_never_resolves(library, mist):
    scope_properties(mist, "page-shell")["width"] = "calc(100% - {space.trim})"
    mist["overrides"] = [{"scope": "page-shell", "reason": "Use a fixed column",
                          "properties": {"width": "{probe.column}"}}]
    entry = impact(library, mist, "space.trim")
    assert entry["uses"] == [{"pointer": "/components/page-shell/properties/width",
                              "property": "width", "via": "space.trim"}]
    assert entry["resolved"] == []


def test_heading_override_leaves_other_levels_on_the_slot_width(library, mist):
    scope_properties(mist, "card.title")["width"] = "calc(100% - {space.trim})"
    mist["overrides"] = [{"scope": "card.title.h2", "reason": "Fix only the default heading width",
                          "properties": {"width": "{probe.column}"}}]
    entry = impact(library, mist, "space.trim")
    pointer = "/components/card/slots/title/properties/width"
    assert entry["uses"] == [{"pointer": pointer, "property": "width", "via": "space.trim"}]
    assert library.json("resolve", "mist", "card.title.h2")["properties"]["width"]["value"] == "928px"
    fallback = library.json("resolve", "mist", "card.title.h3")["properties"]["width"]["value"]
    assert fallback == "calc(100% - 12px)"
    assert [(item["scope"], item["property"], item["source"], item["value"]) for item in entry["resolved"]] == [
        (f"card.title.h{level}", "width", pointer, fallback) for level in (1, 3, 4, 5, 6)]


def test_heading_without_level_overrides_keeps_one_slot_treatment(library, mist):
    scope_properties(mist, "card.title")["width"] = "calc(100% - {space.trim})"
    entry = impact(library, mist, "space.trim")
    assert_treatment(library, entry, "card.title", "width", "/components/card/slots/title/properties/width",
                     "space.trim", "calc(100% - 12px)")


@pytest.mark.parametrize("key", ["metadata", "0"])
def test_override_object_does_not_turn_metadata_into_uses(library, mist, key):
    scope_properties(mist, "page-shell")["width"] = "calc(100% - {space.trim})"
    mist["overrides"] = {key: {"properties": {"width": "calc(100% - {space.trim})",
                                              "max-width": "{space.trim}"}}}
    library.write(mist)
    report = library.validate("mist", accepted=False)
    assert any(item["pointer"] == "/overrides" for item in report["findings"])
    entry, = meaning(library, "impact", "space.trim", "--language", "mist")["languages"]
    assert entry["uses"] == [{"pointer": "/components/page-shell/properties/width",
                              "property": "width", "via": "space.trim"}]
    assert entry["resolved"] is None


def test_invalid_override_sibling_keeps_the_actual_entry_index(library, mist):
    mist["overrides"] = [None, {"scope": "card.media", "reason": "Inset the image",
                                "properties": {"width": "calc(100% - {space.trim})"}}]
    library.write(mist)
    library.validate("mist", accepted=False)
    entry, = meaning(library, "impact", "space.trim", "--language", "mist")["languages"]
    assert entry["uses"] == [{"pointer": "/overrides/1/properties/width", "property": "width", "via": "space.trim"}]
    assert entry["resolved"] is None


def test_arrays_in_place_of_treatment_maps_do_not_create_uses(library, mist):
    props = {"width": "calc(100% - {space.trim})"}
    mist["roles"]["title"] = [props]
    mist["components"]["card"].update({"parts": [props], "states": [props], "slots": [{"properties": props}]})
    mist["components"]["hero"]["slots"]["title"]["states"] = [props]
    library.write(mist)
    library.validate("mist", accepted=False)
    entry, = meaning(library, "impact", "space.trim", "--language", "mist")["languages"]
    assert entry["uses"] == []
    assert entry["resolved"] is None


def test_components_array_does_not_create_grid_uses(library, mist):
    mist["components"] = [{"properties": {"grid-template-columns": "{space.trim} 1fr"}}]
    library.write(mist)
    library.validate("mist", accepted=False)
    entry, = meaning(library, "impact", "space.trim", "--language", "mist")["languages"]
    assert entry["uses"] == []
    assert entry["resolved"] is None


def test_direct_aliases_keep_authored_order_across_treatment_maps(library, mist):
    props = {"width": "{space.trim}"}
    mist["components"]["card"] = {
        "parts": {"content": props},
        "slots": {"title": {"states": {"hover": props}, "properties": props}},
        "states": {"default": props}, "properties": props}
    mist["overrides"] = [{"scope": "card.media@md", "reason": "Set image width", "properties": props}]
    entry = impact(library, mist, "space.trim")
    assert [use["pointer"] for use in entry["uses"]] == [
        "/components/card/parts/content/width", "/components/card/slots/title/states/hover/width",
        "/components/card/slots/title/properties/width", "/components/card/states/default/width",
        "/components/card/properties/width", "/overrides/0/properties/width"]


@pytest.mark.parametrize("columns, expected", [
    ("repeat(auto-fit, minmax({size.tile}, 1fr))", "repeat(auto-fit, minmax(16rem, 1fr))"),
    ("repeat(auto-fill, minmax({size.tile}, 1fr))", "repeat(auto-fill, minmax(16rem, 1fr))"),
    ("repeat(3, {size.tile})", "repeat(3, 16rem)"),
    ("{space.small} minmax({size.tile}, 2fr)", "8px minmax(16rem, 2fr)"),
], ids=["auto-fit", "auto-fill", "fixed-count", "second-track"])
def test_grid_tracks_name_the_collection_items_slot(library, mist, columns, expected):
    token(mist, "size", "tile", "dimension", "16rem")
    scope_properties(mist, "collection.items").update({"display": "grid", "grid-template-columns": columns})
    entry = impact(library, mist, "size.tile")
    assert_treatment(library, entry, "collection.items", "grid-template-columns",
                     "/components/collection/slots/items/properties/grid-template-columns", "size.tile", expected)


def test_repeated_rail_names_one_grid_member_and_resolves_both_tracks(library, mist):
    token(mist, "size", "rail", "dimension", "8rem")
    scope_properties(mist, "listing-card").update({
        "display": "grid", "grid-template-columns": "{size.rail} 1fr {size.rail}"})
    entry = impact(library, mist, "size.rail")
    assert_treatment(library, entry, "listing-card", "grid-template-columns",
                     "/components/listing-card/properties/grid-template-columns", "size.rail", "8rem 1fr 8rem")


@pytest.mark.parametrize("field", ["color", "offsetX", "offsetY", "blur", "spread"])
def test_shadow_field_reaches_both_shadows_and_the_hero(library, mist, field):
    fields = {"color": "{color.ink}", "offsetX": "0px", "offsetY": "2px", "blur": "4px", "spread": "0px"}
    path = "color.ink"
    if field != "color":
        path = "size.depth"
        fields[field] = token(mist, "size", "depth", "dimension", fields[field])
    # Put the alias first so the answer cannot depend on declaration order.
    token(mist, "shadow", "raised", "shadow", "{shadow.card}")
    token(mist, "shadow", "card", "shadow", fields)
    scope_properties(mist, "hero")["box-shadow"] = "{shadow.raised}"
    entry = impact(library, mist, path)
    assert {"token": "shadow.card", "pointer": "/style/shadow/card/$value"} in entry["dependents"]
    assert {"token": "shadow.raised", "pointer": "/style/shadow/raised/$value"} in entry["dependents"]
    assert_treatment(library, entry, "hero", "box-shadow", "/components/hero/properties/box-shadow",
                     "shadow.raised", "0px 2px 4px 0px #123456")


def test_width_mentioned_only_in_an_override_reason_is_not_a_use(library, mist):
    mist["overrides"] = [{"scope": "card.media@md", "reason": "Avoid calc(100% - {space.trim})",
                          "properties": {"max-width": "calc(100% - {space.small})"}}]
    entry = impact(library, mist, "space.trim")
    assert entry["uses"] == []
    assert entry["resolved"] == []


def test_token_extension_notes_create_no_dependency(library, mist):
    mist["style"]["size"]["body"]["$extensions"] = {"notes": {"offsetX": "{space.trim}"}}
    entry = impact(library, mist, "space.trim")
    assert entry["dependents"] == []
    assert entry["uses"] == []
    assert entry["resolved"] == []
