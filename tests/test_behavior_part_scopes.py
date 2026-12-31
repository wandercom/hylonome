"""R1: intentional behaviors may target only constructs and slots."""

from tests.m1_support import add_behavior
from tests.support import assert_finding
from tests.test_resolution import resolved
from tests.test_validation import VALID_VARIANT, set_variant


def test_horizontal_scroll_rejects_part_scope(library, language):
    library.validate()
    add_behavior(language, {"scope": "gallery~phantom", "kind": "horizontal-scroll", "reason": "Wide image strip"})
    library.write(language)
    assert_finding(library.validate(accepted=False), language, "R1",
                   "/behaviors/0/scope", "gallery~phantom")


def test_target_exception_rejects_part_scope(library, language):
    add_behavior(language, {"scope": "nav.links", "kind": "target-exception",
                            "exception": "inline", "reason": "Link inside prose"})
    library.write(language)
    library.validate()
    language["behaviors"][0]["scope"] = "nav~missing-link"
    library.write(language)
    assert_finding(library.validate(accepted=False), language, "R1",
                   "/behaviors/0/scope", "nav~missing-link")


def test_truncate_rejects_part_scope(library, language):
    add_behavior(language, {"scope": "listing-card.title", "kind": "truncate", "lines": 2,
                            "full-content": "listing.html", "reason": "Full title on detail page"})
    library.write(language)
    library.validate()
    language["behaviors"][0]["scope"] = "listing-card~ghost"
    library.write(language)
    assert_finding(library.validate(accepted=False), language, "R1",
                   "/behaviors/0/scope", "listing-card~ghost")


def test_only_second_behavior_has_a_scope_error(library, language):
    add_behavior(language, {"scope": "gallery", "kind": "horizontal-scroll", "reason": "Wide image strip"})
    library.write(language)
    library.validate()
    add_behavior(language, {"scope": "form~absent", "kind": "target-exception",
                            "exception": "inline", "reason": "Link inside prose"})
    library.write(language)
    report = library.validate(accepted=False)
    assert_finding(report, language, "R1", "/behaviors/1/scope", "form~absent")
    assert not [f for f in report["findings"] if f["type"] in {"missing", "violation"}
                and f["pointer"].startswith("/behaviors/0")], report


def test_behavior_rejects_a_part_that_resolves_as_an_override(library, language):
    set_variant(language, VALID_VARIANT)
    language["overrides"] = [{"scope": "listing-card~stack", "properties": {"display": "grid"},
                              "reason": "Arrange card contents"}]
    library.write(language)
    assert resolved(library, "listing-card~stack")["display"] == {
        "value": "grid", "source": "override:listing-card~stack"}
    add_behavior(language, {"scope": "listing-card~stack", "kind": "horizontal-scroll",
                            "reason": "Scroll wide card contents"})
    library.write(language)
    assert_finding(library.validate(accepted=False), language, "R1",
                   "/behaviors/0/scope", "listing-card~stack")
