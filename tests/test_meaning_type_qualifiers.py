"""Unread type qualifiers keep a proposed meaning available for review (M5)."""

import pytest

from tests.support import pointer_value
from tests.test_m5_meaning import CORPUS, by_subject, draft, meaning, saved

SIDEBAR = "--text-size-title-sidebar: 28px;"
TOOLTIP = "--font-body-tooltip: 14px;"
POPOVER = "--font-family-caption-popover: 'Lark Sans';"
DRAWER = "--font-title-drawer: 'Sprig Sans';"


def discover(library, tmp_path, declarations):
    sheet = tmp_path / "tokens.css"
    sheet.write_text(":root { " + declarations + " }")
    artifact = library.json("import-artifact", "--file", sheet, "--kind", "css")["artifact"]
    return by_subject(meaning(library, "discover", "--corpus", CORPUS, "--from", artifact))


@pytest.mark.parametrize("declaration,unread,expected", [
    (SIDEBAR, ["sidebar"], {"property": "font-size", "role": "title"}),
    (TOOLTIP, ["tooltip"], {"property": "font-size", "role": "body"}),
    (POPOVER, ["popover"], {"property": "font-family", "role": "caption"}),
    (DRAWER, ["drawer"], {"property": "font-family", "role": "title"}),
    ("--text-size-heading-panel-hover: 24px;", ["panel"],
     {"property": "font-size", "role": "title", "state": "hover"}),
    ("--font-family-body-pressed-menu: 'Fern Sans';", ["menu"],
     {"property": "font-family", "role": "body", "state": "active"}),
    ("--text-size-panel-title-sidebar: 24px;", ["panel", "sidebar"],
     {"property": "font-size", "role": "title"}),
    ("--font-family-drawer-caption-popover: 'Lark Sans';", ["drawer", "popover"],
     {"property": "font-family", "role": "caption"}),
])
def test_candidate_reports_only_the_unread_qualifiers(library, tmp_path, declaration, unread, expected):
    item, = discover(library, tmp_path, declaration).values()
    assert item["status"] == "candidate"
    assert item["meaning"] == item["candidate"]["meaning"] == expected
    assert item["candidate"].get("unread") == unread
    assert "unread-words" in item["candidate"]["flags"]


def test_sidebar_size_stays_in_style_and_is_listed_as_unplaced(library, tmp_path):
    discover(library, tmp_path, SIDEBAR)
    result = draft(library)
    document, _ = saved(library)
    assert pointer_value(document, "/style/css/text-size-title-sidebar/$value") == "28px"
    assert result["meaning"]["unplaced"] == ["css.text-size-title-sidebar"]
    assert result["meaning"]["placed"] == []


def test_lone_tooltip_size_cannot_supply_body_defaults(library, tmp_path):
    discover(library, tmp_path, TOOLTIP)
    result = draft(library)
    assert result["meaning"]["placed"] == []
    assert result["meaning"]["unplaced"] == ["css.font-body-tooltip"]
    document, _ = saved(library)
    assert pointer_value(document, "/style/css/font-body-tooltip/$value") == "14px"
    for treatment in document["roles"]["body"].values():
        assert treatment["font-size"] != "{css.font-body-tooltip}"


def test_lone_popover_family_cannot_supply_any_role(library, tmp_path):
    discover(library, tmp_path, POPOVER)
    result = draft(library)
    assert result["meaning"]["placed"] == []
    assert result["meaning"]["unplaced"] == ["css.font-family-caption-popover"]
    document, _ = saved(library)
    assert pointer_value(document, "/style/css/font-family-caption-popover/$value") == ["Lark Sans"]
    for role in document["roles"].values():
        for treatment in role.values():
            assert treatment["font-family"] != "{css.font-family-caption-popover}"


def test_drawer_family_is_reported_as_unplaced_coverage(library, tmp_path):
    discover(library, tmp_path, DRAWER)
    result = draft(library)
    assert result["meaning"]["unplaced"] == ["css.font-title-drawer"]
    assert result["meaning"]["placed"] == []
    assert any(f["rule"] == "meaning-unplaced" and f["type"] == "coverage" for f in result["findings"])
    document, _ = saved(library)
    assert pointer_value(document, "/style/css/font-title-drawer/$value") == ["Sprig Sans"]


def test_unqualified_size_and_family_still_supply_role_defaults(library, tmp_path):
    mappings = discover(library, tmp_path, "--text-size-title: 28px; --font-family-caption: 'Lark Sans';")
    for item in mappings.values():
        assert "unread-words" not in item["candidate"]["flags"]
        assert not item["candidate"].get("unread")
    result = draft(library)
    placed = {item["pointer"]: item["subject"] for item in result["meaning"]["placed"]}
    assert placed["/roles/title/neutral/font-size"] == "css.text-size-title"
    assert placed["/roles/caption/neutral/font-family"] == "css.font-family-caption"


def test_accepting_a_qualified_candidate_allows_the_reviewed_placement(library, tmp_path):
    discover(library, tmp_path, TOOLTIP)
    chosen = meaning(library, "choose", CORPUS, "css.font-body-tooltip", "--author", "Reviewer", "--accept")
    assert chosen["status"] == "chosen"
    result = draft(library)
    assert {"pointer": "/roles/body/neutral/font-size", "subject": "css.font-body-tooltip",
            "standing": "chosen"} in result["meaning"]["placed"]
