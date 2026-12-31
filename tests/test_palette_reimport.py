"""Offline Figma snapshots through the draft CLI and the server-rendered palette."""

from io import BytesIO
import json
import random

import pytest

from kinbase_design.figma import snapshot
from tests.html_support import Document
from tests.support import request


def figma_file(colors, version="42"):
    from tests.test_figma_adapter import answering

    # Node IDs stay fixed when the seed changes which fill goes on each node.
    children = []
    for index, (name, value) in enumerate(colors, 1):
        rgb = {key: channel / 255 for key, channel in zip("rgb", bytes.fromhex(value[1:]))}
        children.append({"id": f"1:{index}", "name": name, "fills": [{"type": "SOLID", "color": rgb}]})
    source = {"version": version, "document": {"id": "0:1", "children": children}}
    return answering(**{"/files/palette": json.dumps(source, ensure_ascii=False).encode()})


def pull(library, api):
    return snapshot(library.workspace, "palette", api=api)["artifact"]


def view_palette(app, root):
    working = root / "working.json"
    before = working.read_bytes()
    response = request(app, f"/ingest/drafts/{root.name}")
    assert response["status"] == 200
    assert working.read_bytes() == before
    page = Document(response["body"])
    groups = []
    for section in page.all("section", **{"class": "palette-group"}):
        heading, = section.all("h3")
        rows = []
        for item in section.all("li"):
            value, = item.all("code")
            swatch, = item.all("span")
            assert swatch.attrs["style"] == f"background:{value.text()}"
            rows.append(item.text())  # A labelled row contains both the original step and its hex value.
        groups.append((heading.text(), rows))
    return groups


def draft_palette(library, app, colors):
    from tests.m2_support import draft

    artifact = pull(library, figma_file(colors))
    root, _, summary = draft(library, [artifact], "palette")
    measured = [entry["value"] for entry in summary["measured"]["palette"]]
    assert sorted(measured) == sorted({value for _, value in colors})
    return view_palette(app, root), measured


class InterruptedRead(BytesIO):
    def read(self, size=-1):
        raise InterruptedError


@pytest.mark.parametrize("seed", [*range(8), 9, 18])
def test_renamed_palette_survives_repeat_and_interrupted_read(library, app, seed):
    from tests.m2_support import draft
    from tests.test_m2_capture import tree_hashes

    colors = [("Mist / 900", "#202020"), ("Mist / 50", "#eeeeee"), ("Mist / 100", "#999999")]
    random.Random(seed).shuffle(colors)
    expected = ["50 #eeeeee", "100 #999999", "900 #202020"]
    artifacts = library.workspace / "artifacts"

    first = pull(library, figma_file(colors))
    original = {path: tree_hashes(path) for path in artifacts.iterdir()}
    old, _, _ = draft(library, [first], "before-rename")
    old_working = (old / "working.json").read_bytes()
    assert view_palette(app, old) == [("Mist", expected)]

    renamed = [(name.replace("Mist", "灰色"), value) for name, value in colors]
    api = figma_file(renamed, "43")
    second = pull(library, api)
    assert second != first
    both = tree_hashes(artifacts)
    for path, hashes in original.items():
        assert tree_hashes(path) == hashes
    fresh, _, _ = draft(library, [second], "after-rename")
    fresh_working = (fresh / "working.json").read_bytes()
    assert pull(library, api) == second
    assert tree_hashes(artifacts) == both

    api.opener.open = lambda request, timeout: InterruptedRead()
    with pytest.raises(ValueError, match="Figma request failed"):
        pull(library, api)
    assert tree_hashes(artifacts) == both
    groups = view_palette(app, fresh)
    assert tree_hashes(artifacts) == both
    assert (old / "working.json").read_bytes() == old_working
    assert (fresh / "working.json").read_bytes() == fresh_working
    assert groups == [("灰色", expected)]


def test_cyrillic_scale_keeps_step_spelling_across_all_four_separators(library, app):
    groups, _ = draft_palette(library, app, [
        ("Снег.100", "#222244"), ("Снег_20", "#7799bb"),
        ("Снег-3", "#eef4ff"), ("Снег / 050", "#445577"),
    ])
    assert groups == [("Снег", ["3 #eef4ff", "20 #7799bb", "050 #445577", "100 #222244"])]


def test_competing_families_leave_the_shared_color_under_other_colors(library, app):
    groups, measured = draft_palette(library, app, [
        ("Fern / 70", "#428160"), ("葉 / 70", "#428160"), ("Fern / 90", "#163820"),
        ("Rectangle 1", "#dd5522"), ("123 / 80", "#1133cc"),
    ])
    other = [value for value in measured if value != "#163820"]
    assert groups == [("Fern", ["90 #163820"]), ("Other colors", other)]


def test_two_colors_for_the_same_numeric_step_both_stay_unlabelled(library, app):
    groups, measured = draft_palette(library, app, [
        ("灰色 / 50", "#eeeeee"), ("灰色 / 050", "#559944"),
        ("灰色 / 100", "#999999"), ("灰色 / 900", "#202020"),
    ])
    other = [value for value in measured if value in {"#eeeeee", "#559944"}]
    assert groups == [("灰色", ["100 #999999", "900 #202020"]), ("Other colors", other)]


def test_first_measured_color_orders_families_before_sorting_steps(library, app):
    groups, measured = draft_palette(library, app, [
        ("墨 / 900", "#182030"), ("Sand / 20", "#efd694"),
        ("墨 / 50", "#b0c8ee"), ("Sand / 80", "#886633"),
    ])
    assert measured == ["#182030", "#efd694", "#b0c8ee", "#886633"]
    assert groups == [("墨", ["50 #b0c8ee", "900 #182030"]), ("Sand", ["20 #efd694", "80 #886633"])]


def test_one_letter_in_a_trimmed_family_is_enough(library, app):
    groups, _ = draft_palette(library, app, [("  2藍 / 80  ", "#225599"), ("2藍.5", "#cceeff")])
    assert groups == [("2藍", ["5 #cceeff", "80 #225599"])]


def test_one_color_with_two_steps_in_the_same_family_is_unlabelled(library, app):
    groups, _ = draft_palette(library, app, [("Fern / 20", "#428160"), ("Fern / 70", "#428160")])
    assert groups == [("Other colors", ["#428160"])]


def test_repeated_evidence_for_the_same_color_and_step_still_groups_once(library, app):
    groups, _ = draft_palette(library, app, [("葉 / 70", "#428160"), ("葉.70", "#428160")])
    assert groups == [("葉", ["70 #428160"])]


@pytest.mark.parametrize("name", ["墨 20", "墨:20", "123 / 80", "node_313a32.fill_0", "ingest.v1.20"])
def test_opaque_or_generated_names_do_not_create_a_scale(library, app, name):
    groups, _ = draft_palette(library, app, [(name, "#224466")])
    assert groups == [("Other colors", ["#224466"])]
