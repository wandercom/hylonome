"""B5: collapsed grid tracks must not take space from captured cards."""

import pytest

from kinbase_design.checks.evaluate import breakpoint_at
from kinbase_design.ingest import derive
from kinbase_design.ingest.arrangement import measure
from kinbase_design.ingest.dom import content_nodes
from kinbase_design.language import resolve
from kinbase_design.vocabulary import load

MEMBERS = ["body > article:nth-of-type(1)", "body > article:nth-of-type(2)"]


def grid(width, tracks, card_width, positions, gap=16):
    parent = {"tag": "body", "selector": "body", "box": [0, 0, width, max(y for _, y in positions) + 96],
              "styles": {"display": "grid", "grid-template-columns": tracks,
                         "column-gap": f"{gap}px", "row-gap": "24px"}}
    cards = [{"selector": f"body > article:nth-of-type({i})", "box": [x, y, card_width, 96]}
             for i, (x, y) in enumerate(positions, 1)]
    return parent, cards


@pytest.mark.parametrize("width,tracks,card_width,starts,gap,columns", [
    pytest.param(800, "392px 392px 0px 0px", 392, (0, 408), 16, 2, id="auto-fit"),
    pytest.param(800, "188px 188px 188px 188px", 188, (0, 204), 16, 4, id="reserved-space"),
    pytest.param(930, "300px 300px 300px 0px", 300, (0, 315, 630), 15, 3, id="three-cards"),
    pytest.param(413, "200.5px 200.5px 0px", 200.5, (0, 212.5), 12, 2, id="fractional"),
    pytest.param(800, "383.75px 383.75px 0px 0.5px", 383.75, (0, 399.75), 16, 3, id="subpixel-reserve"),
])
def test_measured_grid_counts_positive_tracks(width, tracks, card_width, starts, gap, columns):
    parent, cards = grid(width, tracks, card_width, [(x, 0) for x in starts], gap)
    group = measure(parent, cards)
    assert group["layout"]["columns"] == columns
    assert group["layout"]["column-gap"] == gap
    assert group["layout"]["row-gap"] == 24
    assert group["members"] == [card["selector"] for card in cards]


def test_collapsed_tracks_do_not_use_up_the_column_limit():
    # The thirteenth track is empty but reserves space after the auto-fit tracks.
    tracks = "200.5px 200.5px " + "0px " * 10 + "200px"
    parent, cards = grid(625, tracks, 200.5, [(0, 0), (212.5, 0)], 12)
    assert measure(parent, cards)["layout"]["columns"] == 3


def test_positive_tracks_still_obey_the_column_limit():
    parent, cards = grid(1024, " ".join(["64px"] * 13), 64, [(0, 0), (80, 0)])
    assert measure(parent, cards)["layout"]["columns"] == 12


@pytest.mark.parametrize("styles", [
    pytest.param({"display": "grid", "grid-template-columns": "0px 0px 0px"}, id="all-zero"),
    pytest.param({"display": "grid", "grid-template-columns": "[start] 188px 188px 188px 188px [end]"},
                 id="named-lines"),
    pytest.param({"display": "flex", "grid-template-columns": "188px 188px 188px 188px"}, id="non-grid"),
    pytest.param({}, id="unsampled"),
])
def test_unusable_tracks_fall_back_to_the_widest_row(styles):
    # Fixed-width cards can overflow zero-width tracks. The second row is wider.
    parent = {"selector": "body", "styles": styles}
    cards = [{"selector": "#fern", "box": [0, 0, 392, 96]},
             {"selector": "#rose", "box": [0, 120, 392, 96]},
             {"selector": "#iris", "box": [408, 120, 392, 96]}]
    layout = measure(parent, cards)["layout"]
    assert layout["columns"] == 2
    assert layout["column-gap"] == 16
    assert layout["row-gap"] == 24


def test_all_zero_tracks_without_sampled_card_boxes_use_one_column():
    parent = {"selector": "body", "styles": {"display": "grid", "grid-template-columns": "0px 0px"}}
    cards = [{"selector": "#fern"}, {"selector": "#iris"}]
    assert measure(parent, cards)["layout"]["columns"] == 1


def test_measuring_collapsed_tracks_preserves_source_order():
    parent, cards = grid(800, "392px 392px 0px 0px", 392, [(408, 0), (0, 0)])
    assert measure(parent, cards)["members"] == MEMBERS


def test_reusable_collection_resolves_the_same_cards_at_each_capture_width(library):
    html = ("<body><article><h2>Ferns</h2><p>Along the path.</p></article>"
            "<article><h2>Irises</h2><p>Beside the pond.</p></article></body>")
    views = []
    for width, tracks, card_width, second in (
            (360, "360px", 360, (0, 120)),
            (800, "392px 392px 0px 0px", 392, (408, 0)),
            (1000, "492px 492px 0px 0px 0px", 492, (508, 0))):
        parent, cards = grid(width, tracks, card_width, [(0, 0), second])
        view = {"artifact": "field-notes", "page": "garden", "width": width, "nodes": [parent],
                "geometry": {card["selector"]: card["box"] for card in cards}}
        view["structure"] = content_nodes(view, html)
        views.append(view)

    vocabulary = load(library.library)
    sources = {"views": views, "tokens": [], "colors": []}
    result = derive("garden", vocabulary, sources)
    assert {view["width"] for view in result["mappings"]} == {360, 800, 1000}
    for view in result["mappings"]:
        group, = view["groups"]
        assert group["members"] == MEMBERS

    document = result["document"]
    columns = {}
    for width in (360, 800, 1000):
        bp = breakpoint_at(document, width)
        props = resolve(document, vocabulary, "collection.items", breakpoint=bp)["properties"]
        assert props["display"]["value"] == "grid"
        assert props["column-gap"]["value"] == "16px"
        assert props["row-gap"]["value"] == "24px"
        columns[width] = props["grid-template-columns"]["value"].replace(" ", "")
    assert columns == {360: "repeat(1,1fr)", 800: "repeat(2,1fr)", 1000: "repeat(2,1fr)"}
