"""Offline checks of the CSS delivered by build-preview."""

import json
import re

from tests.composition_support import language_for_content
from tests.m1_support import add_behavior
from tests.test_versions_assets import bind_font


def preview_css(library, language, tmp_path):
    library.write(language)
    site = library.build(tmp_path / "preview", language["id"])
    return (site / "language.css").read_text()


def declarations(css, selector):
    """Collect declarations for this exact selector in source order."""
    properties = {}
    for target, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if target.strip() == selector:
            for entry in body.split(";"):
                if entry.strip():
                    name, value = entry.split(":", 1)
                    properties[name.strip()] = value.strip()
    return properties


def test_display_name_stays_inside_identity_comment(library, language, tmp_path):
    language["name"] = "Dusk */ Dawn"
    css = preview_css(library, language, tmp_path)
    comments = re.findall(r"/\*(.*?)\*/", css, re.S)
    identity = next(comment for comment in comments if "Dusk" in comment)
    assert "Dawn" in identity
    assert json.loads(identity[identity.index("{"):])["name"] == language["name"]


def test_packaged_font_binds_to_first_family(library, language, tmp_path):
    bind_font(library, language, tmp_path)
    language["style"]["type"]["family"]["$value"] = ["Fixture Sans", "sans-serif"]
    css = preview_css(library, language, tmp_path)
    face = declarations(css, "@font-face")
    assert "assets/fixture-font-regular.ttf" in face["src"]
    assert face["font-family"].strip("'\"") == "Fixture Sans"


def test_card_part_and_h3_overrides_start_at_768px(library, language, tmp_path):
    document = language_for_content(library, language)
    document["overrides"] = [
        {"scope": "card~pair@md", "properties": {"display": "flex"}, "reason": "Align facts on wide cards"},
        {"scope": "card.title.h3@md", "properties": {"font-size": "{size.large}"}, "reason": "Larger nested titles"},
    ]
    css = preview_css(library, document, tmp_path)
    media = re.search(r"@media\s*\(min-width:\s*768px\)\s*\{((?:[^{}]|\{[^{}]*\})*)\}", css)
    assert media, "Missing 768px media query"
    pair = '[data-kd-construct="card"] [data-kd-part="pair"]'
    title = '[data-kd-construct="card"] [data-kd-slot="card.title"]:is(h3)'
    assert declarations(media[1], pair).get("display") == "flex"
    assert declarations(media[1], title).get("font-size") == "1.5rem"


def test_title_truncates_at_two_lines(library, language, tmp_path):
    add_behavior(language, {"scope": "listing-card.title", "kind": "truncate", "lines": 2,
                            "full-content": "listing.html", "reason": "Full title on detail page"})
    css = preview_css(library, language, tmp_path)
    title = declarations(css, '[data-kd-construct="listing-card"] [data-kd-slot="listing-card.title"]')
    assert title["display"] == "-webkit-box"
    assert title["-webkit-box-orient"] == "vertical"
    assert title["-webkit-line-clamp"] == "2"
    assert title["overflow"] == "hidden"


def test_gallery_scrolls_horizontally(library, language, tmp_path):
    add_behavior(language, {"scope": "gallery", "kind": "horizontal-scroll", "reason": "Scroll the image strip"})
    css = preview_css(library, language, tmp_path)
    gallery = declarations(css, '[data-kd-construct="gallery"]')
    assert gallery["overflow-x"] == "auto"
    assert gallery["overscroll-behavior-x"] == "contain"
