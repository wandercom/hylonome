"""WCAG 2.5.8 spacing around a small target and its neighboring rectangles."""

import pytest

from kinbase_design.checks.evaluate import Evaluation
from kinbase_design.checks.grouping import group_rendered
from kinbase_design.checks.math import spacing_exception
from kinbase_design.findings import report
from tests.test_m6_verify import blocking, verify
from tests.test_verify_empty_space import WIDTHS, site

SMALL = (45, 45, 10, 10)
WIDE = (60, 45, 80, 10)


@pytest.mark.parametrize("neighbor", [
    WIDE,
    (45, 60, 10, 80),
    (58, 58, 70, 8),
    (0, 42, 38.5, 16),
], ids=["wide", "tall", "diagonal-corner", "fractional-edge"])
def test_nearby_rectangle_blocks_spacing_despite_distant_centers(neighbor):
    assert not spacing_exception(SMALL, [neighbor])


@pytest.mark.parametrize("neighbor", [
    (68, 10, 10, 80),
    (10, 68, 80, 10),
    (68, 45, 10, 10),
], ids=["narrow", "short", "small-square"])
def test_overlapping_circles_block_spacing_even_when_the_rectangle_is_clear(neighbor):
    # The nearest edge is 18px from the small target's center, but the centers are only 23px apart.
    assert not spacing_exception(SMALL, [neighbor])


def test_a_full_size_target_among_clear_neighbors_still_blocks_spacing():
    neighbors = [(0, 0, 10, 10), (60, 38, 80, 24), (90, 90, 10, 10)]
    assert not spacing_exception(SMALL, neighbors)


def test_a_neighbor_undersized_in_both_dimensions_can_block_spacing_by_its_corner():
    # Only the middle rectangle intrudes. All three centers are more than 24px away.
    neighbors = [(0, 0, 10, 10), (58, 58, 22, 22), (90, 90, 10, 10)]
    assert not spacing_exception(SMALL, neighbors)


@pytest.mark.parametrize("neighbor", [
    (0, 42, 38, 16),
    (38, 62, 24, 24),
    (69, 45, 10, 10),
    (59, 59, 70, 8),
], ids=["tangent-edge", "tangent-full-size", "tangent-circles", "clear-corner"])
def test_tangency_or_clearance_allows_spacing(neighbor):
    assert spacing_exception(SMALL, [neighbor])


def assert_uncovered_small_link(result, widths):
    small = [f for f in blocking(result, "target-size") if f["measured"] == {"width": 10, "height": 10}]
    assert len(small) == 1, result
    finding = small[0]
    assert finding["type"] == "violation" and finding["exception"] is None
    assert finding["criterion"] == "WCAG 2.5.8" and finding["threshold"] == 24
    assert {item["width"] for item in finding["occurrences"]} == set(widths)
    assert result["accepted"] is False


def observed_target(index, box):
    # Unmarked links share the "page" target label in checks/observe.js.
    return {"index": index, "target": "page", "slot": None, "box": list(box), "scroll": list(box[2:]),
            "visible": True, "interactive": True, "disabled": False, "directText": "", "clipped": False,
            "image": False, "control": False, "inline": False, "userAgent": False, "equivalent": False}


def test_evaluation_only_excuses_the_wide_link(language, vocabulary):
    nodes = [observed_target(1, SMALL), observed_target(2, WIDE)]
    evaluation = Evaluation(language, vocabulary)
    for width in WIDTHS:
        evaluation.snapshot("trails", width, {"nodes": nodes, "pageWidth": width}, {})
    result = report(language["id"], group_rendered(evaluation.findings))
    assert_uncovered_small_link(result, WIDTHS)
    # The wide link's own circle is clear of the small link.
    covered = [f for f in result["findings"] if f["rule"] == "target-size" and f["exception"] == "spacing"]
    assert [f["measured"] for f in covered] == [{"width": 80, "height": 10}]


@pytest.mark.parametrize("attributes, exception", [
    ({"inline": True}, "inline"),
    ({"equivalent": True}, "equivalent"),
    ({"control": True, "nativeControl": True, "userAgent": True}, "user-agent"),
], ids=["inline-link", "equivalent-link", "native-control"])
def test_crowding_preserves_other_automatic_exceptions(language, vocabulary, attributes, exception):
    small = observed_target(1, SMALL)
    small.update(attributes)
    neighbor = observed_target(2, (60, 38, 80, 24))
    evaluation = Evaluation(language, vocabulary)
    evaluation.snapshot("trails", 1280, {"nodes": [small, neighbor], "pageWidth": 1280}, {})
    targets = [f for f in evaluation.findings if f["rule"] == "target-size"]
    assert [f["exception"] for f in targets] == [exception]


@pytest.mark.browser
def test_verify_reports_an_uncovered_violation_for_the_small_link(library, language, tmp_path, page):
    body = ('<nav><a href="#pond" aria-label="Pond"></a><a href="#ridge" aria-label="Ridge"></a></nav>'
            '<main><p id="pond">Pond</p><p id="ridge">Ridge</p></main>')
    css = """<style>
      nav {height:80px}
      a {display:block; position:absolute; top:45px; height:10px; background:currentColor}
      a[href="#pond"] {left:45px; width:10px}
      a[href="#ridge"] {left:60px; width:80px}
    </style>"""
    path = site(tmp_path, body, name="Trails", extra=css)
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(path.as_uri())
        assert page.locator('a[href="#pond"]').bounding_box() == {"x": 45, "y": 45, "width": 10, "height": 10}
        assert page.locator('a[href="#ridge"]').bounding_box() == {"x": 60, "y": 45, "width": 80, "height": 10}

    result = verify(library, language["id"], path, "--no-javascript", code=1)
    assert result["checked"]["widths"] == list(WIDTHS)
    assert_uncovered_small_link(result, result["checked"]["widths"])
