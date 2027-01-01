"""Generate comparisons follow current preferences and preserve answered rounds."""

import json

import pytest

from tests.m2_support import dereference, read_json
from tests.m3_support import candidate_directory, choose, generate, log_bytes, pair, settled, start
from tests.m4_kinbase_support import configure, fact, kinbase_seam, machine_fact, set_facts
from tests.test_versions_assets import expected_hash

BRIEF = "A quiet reading room"


@pytest.fixture
def neutral_session(library):
    configure(library, library.project / "no-such-kinbase", library.project, standard_keys={}, direction_keys={})
    # The last permitted round must still be replaceable until it has an answer.
    with (library.project / "kinbase-design.toml").open("a") as config:
        config.write("\n[generate]\nround_cap = 2\n")
    session, root, _ = start(library, BRIEF)
    return session, root


def suggest(seam, dimensions):
    set_facts(seam, **{"design/brand": machine_fact(dimensions=dimensions, standing="prevalent")})


def candidate_document(library, session, candidate):
    directory = candidate_directory(library, session, candidate)
    document = read_json(directory / "working.json")
    assert candidate["hash"] == expected_hash(document)
    return document


def assert_shape(library, session, current, expected):
    for side in ("a", "b"):
        candidate = current[side]
        assert candidate["values"]["shape"] == expected
        document = candidate_document(library, session, candidate)
        radius = document["components"]["hero"]["properties"]["border-radius"]
        assert dereference(document["style"], radius) == f"{expected:g}px"


def test_prevalent_shape_seeds_both_candidates_without_settling_shape(library, kinbase_seam):
    suggest(kinbase_seam, {"shape": 26})
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert first["round"] == 1
    assert_shape(library, session, first, 26)
    assert "shape" in settled(library, session, root)["unsettled"]


def test_prevalent_hue_starts_the_first_comparison_and_remains_a_choice(library, kinbase_seam):
    suggest(kinbase_seam, {"hue-family": 155})
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert first["round"] == 1
    assert "hue-family" in first["dimensions"]
    assert first["a"]["values"]["hue-family"] == 155
    assert first["b"]["values"]["hue-family"] == 205
    assert "hue-family" in settled(library, session, root)["unsettled"]


def test_interview_replaces_both_unanswered_candidates_in_round_one(library, neutral_session):
    session, root = neutral_session
    first = pair(library, session, root)
    assert_shape(library, session, first, 12)
    old_hashes = {first["a"]["hash"], first["b"]["hash"]}
    generate(library, "interview", session, "--answers", '{"shape": 28}')
    refreshed = pair(library, session, root)
    assert first["round"] == refreshed["round"] == 1
    assert_shape(library, session, refreshed, 28)
    assert old_hashes.isdisjoint({refreshed["a"]["hash"], refreshed["b"]["hash"]})
    assert pair(library, session, root)["pair"] == refreshed["pair"]
    assert log_bytes(root) == b""


def test_pinning_and_removing_shape_refreshes_the_same_unanswered_round(library, neutral_session):
    session, root = neutral_session
    first = pair(library, session, root)
    assert first["round"] == 1
    assert_shape(library, session, first, 12)
    generate(library, "moodboard", session, "--pin", "shape-2")
    pinned = pair(library, session, root)
    assert pinned["round"] == 1
    assert_shape(library, session, pinned, 21.6)
    assert log_bytes(root) == b""
    generate(library, "moodboard", session, "--remove", "shape-2")
    restored = pair(library, session, root)
    assert restored["round"] == 1
    assert_shape(library, session, restored, 12)
    assert log_bytes(root) == b""


def test_round_two_refresh_keeps_the_chosen_hue_and_original_record(library, neutral_session):
    session, root = neutral_session
    first = pair(library, session, root)
    assert first["round"] == 1 and "hue-family" in first["dimensions"]
    hue = first["b"]["values"]["hue-family"]
    decision = choose(library, session, root, first, "B", comment="Keep this hue")
    history = log_bytes(root)
    second = pair(library, session, root)
    assert second["round"] == 2
    assert second["a"]["values"]["density"] == second["b"]["values"]["density"] == 8
    generate(library, "interview", session, "--answers", '{"density": 14}')
    refreshed = pair(library, session, root)
    assert refreshed["round"] == 2
    for side in ("a", "b"):
        assert refreshed[side]["values"]["density"] == 14
        assert refreshed[side]["values"]["hue-family"] == hue
        document = candidate_document(library, session, refreshed[side])
        gap = document["components"]["hero"]["properties"]["gap"]
        assert dereference(document["style"], gap) == "14px"
    state = settled(library, session, root)
    assert state["settled"]["hue-family"] == {"value": hue, "choices": [decision["id"]]}
    assert log_bytes(root) == history


def test_removing_a_pin_restores_the_interview_answer_over_a_suggestion(library, kinbase_seam):
    suggest(kinbase_seam, {"shape": 26})
    session, root, _ = start(library, BRIEF)
    generate(library, "interview", session, "--answers", '{"shape": 28}')
    generate(library, "moodboard", session, "--pin", "shape-2")
    assert_shape(library, session, pair(library, session, root), 21.6)
    generate(library, "moodboard", session, "--remove", "shape-2")
    assert_shape(library, session, pair(library, session, root), 28)
    assert log_bytes(root) == b""


def test_suggestions_fill_only_dimensions_left_open_by_the_brief_and_palette(library, kinbase_seam, tmp_path):
    suggest(kinbase_seam, {"shape": 26, "hue-family": 155, "type-pairing": "serif"})
    palette = tmp_path / "leaves.json"
    palette.write_text(json.dumps({"leaf": {"$type": "color", "$value": "#00ff00"}}))
    artifact = library.json("import-artifact", "--file", palette, "--kind", "dtcg")["artifact"]
    session, root, _ = start(library, "A formal reading room", [artifact])
    first = pair(library, session, root)
    assert_shape(library, session, first, 2)
    assert first["a"]["values"]["hue-family"] == 120
    assert first["b"]["values"]["hue-family"] == 170
    assert first["a"]["values"]["type-pairing"] == first["b"]["values"]["type-pairing"] == "serif"


def test_fixed_shape_and_effective_choice_take_precedence_over_suggestions(library, kinbase_seam):
    suggest(kinbase_seam, {"shape": 26, "hue-family": 155})
    fixed = machine_fact(dimensions={"shape": 6}, identity="fact-shape", scope="rhythm")
    set_facts(kinbase_seam, **{"design/rhythm": fixed})
    session, root, _ = start(library, BRIEF)
    offered = pair(library, session, root)
    assert offered["a"]["values"]["hue-family"] == 155
    generate(library, "interview", session, "--answers", '{"hue-family": 80}')
    first = pair(library, session, root)
    assert offered["round"] == first["round"] == 1
    assert_shape(library, session, first, 6)
    assert first["a"]["values"]["hue-family"] == 80
    choose(library, session, root, first, "B")
    following = pair(library, session, root)
    assert_shape(library, session, following, 6)
    for side in ("a", "b"):
        assert following[side]["values"]["hue-family"] == first["b"]["values"]["hue-family"]


def test_lower_standing_dimensions_do_not_authorize_pointer_assignments(library, kinbase_seam):
    standard = machine_fact(dimensions={"shape": 18}, values={"/style/color/brand/$value": "#ff00ff"},
                            standing="present", scope="rhythm", identity="fact-rhythm")
    set_facts(kinbase_seam, **{"design/rhythm": standard})
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert "shape" in settled(library, session, root)["unsettled"]
    for side in ("a", "b"):
        assert first[side]["values"]["shape"] == 18
        document = candidate_document(library, session, first[side])
        brand = document["roles"]["label"]["primary"]["color"]
        assert dereference(document["style"], brand) != "#ff00ff"


@pytest.mark.parametrize("case", [
    "untrusted", "wrong-scope", "conflict", "unknown", "direction", "free-text", "unrelated-json", "out-of-range",
])
def test_ineligible_suggestions_leave_the_neutral_shape_unchanged(library, kinbase_seam, case):
    standard = machine_fact(dimensions={"shape": 26}, standing="prevalent")
    key = "design/brand"
    if case == "untrusted":
        standard["trusted"] = False
    elif case == "wrong-scope":
        standard["current"]["scope"] = "rhythm"
    elif case in {"conflict", "unknown"}:
        standard["state"] = case
    elif case == "direction":
        key = "design/direction"
    elif case == "free-text":
        standard = fact("Use a radius of 26px.", standing="prevalent")
    elif case == "unrelated-json":
        standard = fact(json.dumps({"shape": 26}), standing="prevalent")
    elif case == "out-of-range":
        standard = machine_fact(dimensions={"shape": 33}, standing="prevalent")
    set_facts(kinbase_seam, **{key: standard})
    session, root, _ = start(library, BRIEF)
    assert_shape(library, session, pair(library, session, root), 12)
    assert "shape" in settled(library, session, root)["unsettled"]
