"""Revision pointers must address existing array elements by their canonical indices."""

import copy
import json
import shutil

import pytest

from tests.m1_support import token
from tests.support import pointer_value
from tests.test_m2_capture import tree_hashes


@pytest.fixture
def reed(library, language):
    document = copy.deepcopy(language)
    document["id"], document["name"] = "reed", "Reed"
    token(document, "space", "room", "dimension", "16px")
    document["style"]["fade"] = {"$type": "gradient", "$value": [
        {"color": "{color.ink}", "position": 0}, {"color": "#ffffff", "position": 1}]}
    document["overrides"] = [
        {"scope": "listing-card", "reason": "Compact cards", "properties": {"padding": "{space.small}"}},
        {"scope": "hero", "reason": "Keep the heading close", "properties": {"gap": "{space.small}"}},
    ]
    library.write(document)
    shutil.copytree(library.path().parent / "assets", library.path("reed").parent / "assets")
    library.validate("reed")
    return document


def reject_revision(library, changes, *args):
    result = library.json("revise-language", "reed", "--changes", json.dumps(changes), *args, code=2)
    assert result["error"].strip()


def test_leading_zero_cannot_change_first_reason(library, reed):
    reject_revision(library, {"/overrides/00/reason": "Softer spacing"})
    assert library.read("reed")["overrides"][0]["reason"] == reed["overrides"][0]["reason"]


def test_leading_zero_cannot_change_second_gap(library, reed):
    reject_revision(library, {"/overrides/01/properties/gap": "{space.room}"})
    assert library.read("reed")["overrides"][1] == reed["overrides"][1]


def test_arabic_indic_zero_cannot_move_a_gradient_stop(library, reed):
    reject_revision(library, {"/style/fade/$value/٠/position": 0.25})
    assert library.read("reed")["style"]["fade"]["$value"] == reed["style"]["fade"]["$value"]


def test_fullwidth_one_cannot_create_a_revision(library, reed):
    reject_revision(library, {"/overrides/１/reason": "Roomier heading"})
    assert library.read("reed") == reed
    assert library.json("language-history", "reed")["revisions"] == []


def test_bad_index_rejects_entire_batch_before_save_or_preview(library, reed, tmp_path):
    # Start with real snapshots and a history entry so that loss of either is visible.
    initial = {"/overrides/0/reason": "Narrow cards"}
    receipt = library.json("revise-language", "reed", "--changes", json.dumps(initial))
    assert receipt["changed"] is True
    working = library.path("reed")
    revisions = working.with_name("revisions.json")
    versions = working.parent / "versions"
    before = working.read_bytes(), revisions.read_bytes()
    snapshots = tree_hashes(versions)
    assert snapshots
    output = tmp_path / "preview"
    changes = {"/style/color/ink/$value": "#334455", "/overrides/000/reason": "Wider cards"}
    reject_revision(library, changes, "--out", output)
    assert (working.read_bytes(), revisions.read_bytes()) == before
    assert tree_hashes(versions) == snapshots
    assert not output.exists()


def test_second_array_in_a_pointer_also_requires_a_canonical_index(library, reed):
    reed["style"]["$extensions"] = {"notes": [{"overrides": reed["overrides"]}]}
    library.write(reed)
    library.validate("reed")
    reject_revision(library, {"/style/$extensions/notes/0/overrides/01/reason": "Roomier heading"})
    assert library.read("reed") == reed


def test_missing_override_cannot_be_a_change_parent(library, reed):
    reject_revision(library, {"/overrides/2/reason": "More space"})
    assert library.read("reed") == reed


def test_leading_zero_cannot_replace_an_array_element(library, reed):
    reject_revision(library, {"/style/fade/$value/01": {"color": "#334455", "position": 1}})
    assert library.read("reed") == reed


def test_missing_array_element_cannot_be_added_like_a_dictionary_leaf(library, reed):
    reject_revision(library, {"/style/fade/$value/2": {"color": "#334455", "position": 1}})
    assert library.read("reed") == reed


def test_canonical_indices_edit_the_requested_elements(library, reed):
    changes = {"/overrides/0/reason": "Softer spacing", "/overrides/1/properties/gap": "{space.room}",
               "/overrides/1/reason": "Roomier heading", "/style/fade/$value/0/position": 0.25,
               "/style/fade/$value/1": {"color": "#334455", "position": 1}}
    receipt = library.json("revise-language", "reed", "--changes", json.dumps(changes))
    assert receipt["changed"] is True
    current = library.read("reed")
    for pointer, value in changes.items():
        assert pointer_value(current, pointer) == value


def test_two_digit_index_edits_the_eleventh_stop(library, reed):
    stops = [{"color": "{color.ink}", "position": i / 10} for i in range(11)]
    reed["style"]["fade"]["$value"] = stops
    library.write(reed)
    changes = {"/style/fade/$value/10/color": "#334455"}
    receipt = library.json("revise-language", "reed", "--changes", json.dumps(changes))
    assert receipt["changed"] is True
    expected = stops[:10] + [{"color": "#334455", "position": 1}]
    assert library.read("reed")["style"]["fade"]["$value"] == expected


def test_numeric_and_escaped_dictionary_keys_allow_a_new_leaf(library, reed):
    reed["style"]["$extensions"] = {"00": {"a/b~": {}}}
    library.write(reed)
    changes = {"/style/$extensions/00/a~1b~0/１": "Roomier heading"}
    receipt = library.json("revise-language", "reed", "--changes", json.dumps(changes))
    assert receipt["changed"] is True
    assert library.read("reed")["style"]["$extensions"] == {"00": {"a/b~": {"１": "Roomier heading"}}}
