"""B6/B15/B17: advisory standards seed comparisons, and open offers follow current preferences."""

import fcntl
from importlib import import_module
import json
from urllib.parse import urlencode

import pytest

from kinbase_design import checks, generate
from tests.html_support import Document
from tests.m2_support import dereference, provenance_at, read_json
from tests.m3_support import candidate_directory, choose, log_bytes, log_records, pair, settled, start
from tests.m4_kinbase_support import configure, fact, kinbase_seam, machine_fact, set_facts
from tests.support import request
from tests.test_generate_stale_pairs import assert_rejected, library
from tests.test_m4_kinbase_facts import raw_settled

BRIEF = "A quiet reading room"


@pytest.fixture(autouse=True)
def local_project(library, monkeypatch):
    # In-process operations and CLI calls must see the same isolated configuration.
    monkeypatch.chdir(library.project)
    configure(library, library.project / "no-such-kinbase", library.project)


def suggestion(dimensions, *, standing="prevalent", **options):
    return machine_fact(dimensions=dimensions, standing=standing, **options)


def values(offered, dimension):
    return tuple(offered[side]["values"][dimension] for side in ("a", "b"))


def radius(library, session, candidate):
    directory = candidate_directory(library, session, candidate)
    document = read_json(directory / "working.json")
    return dereference(document["style"], document["components"]["hero"]["properties"]["border-radius"])


def retained_draft(library, session, monkeypatch):
    empty = library.project / "empty-playwright-installation"
    empty.mkdir()
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(empty))
    with pytest.raises(checks.CheckUnavailable, match="draft retained"):
        generate.derive(library.library, library.workspace, session, "reading-room")
    return library.workspace / "drafts" / "reading-room"


def test_shape_suggestion_seeds_both_candidates_without_answering_the_interview(app, library, kinbase_seam):
    set_facts(kinbase_seam, **{"design/brand": suggestion({"shape": 26})})
    session, root, seeds = start(library, BRIEF)
    response = request(app, f"/generate/{session}/interview")
    assert response["status"] == 200, response["body"]
    page = Document(response["body"])
    selected, = [field for field in page.all("input", name="shape") if "checked" in field.attrs]
    assert json.loads(selected.attrs["value"]) == seeds["shape"] == 12

    first = pair(library, session, root)
    assert first["round"] == 1
    assert values(first, "shape") == (26, 26)
    for side in ("a", "b"):
        assert radius(library, session, first[side]) == "26px"
    assert "shape" in settled(library, session, root)["unsettled"]
    assert log_bytes(root) == b""


@pytest.mark.parametrize("shape, formality, radii, tones, radius_a, tracking_a", [
    (9.60001, 0.30001, (0.00001, 19.20001), (0.00001, 0.60001), "0.00001px", "0.000006px"),
    (11, 0.4, (1.4, 20.6), (0.1, 0.7), "1.4px", "0.06px"),
])
def test_compared_priors_keep_decimal_pixel_endpoints(library, kinbase_seam, monkeypatch, shape,
                                                      formality, radii, tones, radius_a, tracking_a):
    fixed = {"hue-family": 120, "value-contrast": 1, "saturation": 0.5,
             "type-pairing": "serif", "type-scale": 1.25, "density": 8}
    set_facts(kinbase_seam, **{
        "design/brand": suggestion({"shape": shape, "formality": formality}),
        "design/rhythm": machine_fact(dimensions=fixed, scope="rhythm", identity="fact-rhythm"),
    })
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert first["dimensions"] == ["shape", "formality"]
    assert values(first, "shape") == radii
    assert values(first, "formality") == tones
    assert radius(library, session, first["a"]) == radius_a
    directory = candidate_directory(library, session, first["a"])
    assert read_json(directory / "working.json")["style"]["type"]["tracking"]["$value"] == tracking_a
    assert pair(library, session, root) == first

    choose(library, session, root, first, "A")
    following = pair(library, session, root)
    assert values(following, "shape") == (radii[0], radii[0])
    assert values(following, "formality") == (tones[0], tones[0])
    # The chosen endpoints also feed the mood board and the interview samples.
    board = generate.moodboard(library.library, library.workspace, session)
    item = next(item for item in board if item["id"] == "whimsy-1")
    style = read_json(library.workspace / item["preview"] / "working.json")["style"]
    assert style["shape"]["radius"]["$value"] == radius_a
    assert style["type"]["tracking"]["$value"] == tracking_a
    samples = generate.interview_samples(library.library, library.workspace, session)
    for dimension, chosen in (("shape", radii[0]), ("formality", tones[0])):
        question, = [entry for entry in samples if entry["dimension"] == dimension]
        selected, = [candidate for candidate in question["candidates"] if candidate["selected"]]
        assert selected["values"][dimension] == chosen and type(selected["values"][dimension]) is float
    draft = retained_draft(library, session, monkeypatch)
    style = read_json(draft / "working.json")["style"]
    assert style["shape"]["radius"]["$value"] == radius_a
    assert style["type"]["tracking"]["$value"] == tracking_a


def test_neither_widens_around_only_the_trusted_standard(library, kinbase_seam):
    untrusted = suggestion({"hue-family": 75}, scope="rhythm", identity="fact-untrusted")
    untrusted["trusted"] = False
    set_facts(kinbase_seam, **{
        "design/brand": suggestion({"hue-family": 155}),
        "design/rhythm": untrusted,
        "design/direction": suggestion({"hue-family": 220}, identity="fact-direction"),
    })
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert first["round"] == 1 and "hue-family" in first["dimensions"]
    assert values(first, "hue-family") == (155, 205)
    choose(library, session, root, first, "neither")
    retry = pair(library, session, root)
    assert retry["round"] == 2 and retry["pair"] != first["pair"]
    assert values(retry, "hue-family") == (110, 200)
    assert retry["variation"]["hue-family"]["distance"] > first["variation"]["hue-family"]["distance"]
    assert "hue-family" in settled(library, session, root)["unsettled"]


def test_present_standard_can_seed_type_and_tone_alongside_a_compared_dimension(library, kinbase_seam):
    other = {"type-pairing": "serif", "type-scale": 1.5, "formality": 0.85, "whimsy": 0.75}
    entry = suggestion({"value-contrast": 0.5, **other}, standing="present")
    set_facts(kinbase_seam, **{"design/brand": entry})
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert values(first, "value-contrast") == (0.2, 0.8)
    for dimension, expected in other.items():
        assert values(first, dimension) == (expected, expected)
    assert not settled(library, session, root)["settled"]


@pytest.mark.parametrize("brand, rhythm", [((26, "prevalent"), (4, "present")),
                                          ((4, "present"), (26, "prevalent"))])
def test_only_the_disputed_dimension_falls_back_in_either_scope_order(library, kinbase_seam, brand, rhythm):
    set_facts(kinbase_seam, **{
        "design/brand": suggestion({"shape": brand[0], "density": 14}, standing=brand[1]),
        "design/rhythm": suggestion({"shape": rhythm[0], "density": 14}, standing=rhythm[1],
                                    scope="rhythm", identity="fact-rhythm"),
    })
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert values(first, "shape") == (12, 12)
    assert values(first, "density") == (14, 14)


@pytest.mark.parametrize("palette, hues, saturation", [(False, (195, 245), 0.2), (True, (200, 250), 0.6)])
def test_brief_and_palette_win_even_when_their_seeds_equal_defaults(library, kinbase_seam, tmp_path,
                                                                   palette, hues, saturation):
    set_facts(kinbase_seam, **{"design/brand": suggestion({
        "hue-family": 155, "saturation": 0.2, "shape": 26, "density": 14,
    })})
    brief = tmp_path / "tone.txt"
    brief.write_text("formal")
    artifacts = [library.json("import-artifact", "--file", brief, "--kind", "brief")["artifact"]]
    if palette:
        source = tmp_path / "palette.json"
        source.write_text(json.dumps({"color": {"$type": "color", "cove": {"$value": "#3399cc"}}}))
        artifacts.append(library.json("import-artifact", "--file", source, "--kind", "dtcg")["artifact"])
    session, root, _ = start(library, "A blue and teal reading room", artifacts)
    first = pair(library, session, root)
    assert first["round"] == 1
    assert values(first, "hue-family") == hues
    assert values(first, "saturation") == (saturation, saturation)
    assert values(first, "shape") == (2, 2)
    assert values(first, "density") == (14, 14)


@pytest.mark.parametrize("case", ["untrusted", "missing-trust", "non-boolean-trust", "wrong-scope",
                                  "conflict", "unknown", "missing-standing", "direction"])
def test_ineligible_facts_leave_the_ordinary_shape(library, kinbase_seam, case):
    entry = suggestion({"shape": 26})
    if case == "untrusted":
        entry["trusted"] = False
    elif case == "missing-trust":
        del entry["trusted"]
    elif case == "non-boolean-trust":
        entry["trusted"] = 1
    elif case == "wrong-scope":
        entry["current"]["scope"] = "rhythm"
    elif case in {"conflict", "unknown"}:
        entry["state"] = case
    elif case == "missing-standing":
        del entry["current"]["standing"]
    key = "design/direction" if case == "direction" else "design/brand"
    set_facts(kinbase_seam, **{key: entry})
    session, root, _ = start(library, BRIEF)
    assert values(pair(library, session, root), "shape") == (12, 12)


@pytest.mark.parametrize("entry", [
    pytest.param(fact("Use a formal shape with a 26px radius.", standing="prevalent"), id="prose"),
    pytest.param(fact('{"dimensions":{"shape":26}}', standing="prevalent"), id="missing-envelope"),
    pytest.param(fact('{"kinbase-design":{"dimensions":{"shape":26}}', standing="present"), id="bad-json"),
    pytest.param(suggestion({"shape": 26, "density": 17}), id="outside-domain"),
    pytest.param(suggestion({"shape": 26, "color": 5}), id="unsupported-dimension"),
    pytest.param(suggestion({"shape": 26}, values={"shape": 4}), id="invalid-pointer"),
])
def test_invalid_statements_supply_no_partial_priors(library, kinbase_seam, entry):
    set_facts(kinbase_seam, **{"design/brand": entry})
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert values(first, "shape") == (12, 12)
    assert values(first, "density") == (8, 8)


def test_only_dimensions_from_a_mixed_statement_seed_comparisons(library, kinbase_seam):
    statement = {"kinbase-design": {
        "dimensions": {"shape": 26},
        "values": {"/style/shape/radius/$value": "4px"},
        "mappings": {"reading": {"shape.radius": {"property": "border-radius"}}},
    }}
    set_facts(kinbase_seam, **{"design/brand": fact(json.dumps(statement), standing="present")})
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert values(first, "shape") == (26, 26)
    for side in ("a", "b"):
        assert radius(library, session, first[side]) == "26px"


def test_saved_suggestions_refresh_at_derive_without_changing_board_or_draft(library, kinbase_seam, monkeypatch):
    set_facts(kinbase_seam, **{"design/brand": suggestion({"shape": 4})})
    session, root, _ = start(library, BRIEF)
    set_facts(kinbase_seam, **{"design/brand": suggestion({"shape": 26}, standing="present")})
    board = generate.moodboard(library.library, library.workspace, session)
    tile, = [item for item in board if item["id"] == "hue-family-1"]
    assert radius(library, session, tile) == "12px"
    first = pair(library, session, root)
    assert values(first, "shape") == (4, 4)

    draft = retained_draft(library, session, monkeypatch)
    assert read_json(draft / "state.json")["generation"]["values"]["shape"] == 12
    assert read_json(draft / "working.json")["style"]["shape"]["radius"]["$value"] == "12px"
    provenance = read_json(draft / "provenance.json")
    assert provenance_at(provenance, "/style/shape/radius/$value")["kind"] != "source"
    assert not [p for p in provenance.values() if p.get("artifact", "").startswith("kinbase:")]
    assert_rejected(library, session, root, first, "A")
    refreshed = pair(library, session, root)
    assert refreshed["round"] == 1 and refreshed["pair"] != first["pair"]
    assert values(refreshed, "shape") == (26, 26)
    assert "shape" in settled(library, session, root)["unsettled"]


def test_interview_and_active_pins_in_board_order_take_precedence_below_fixed_inputs(library, kinbase_seam):
    set_facts(kinbase_seam, **{
        "design/brand": suggestion({"shape": 26, "density": 14}),
        "design/rhythm": machine_fact(dimensions={"density": 10}, scope="rhythm", identity="fact-rhythm"),
    })
    session, root, _ = start(library, BRIEF)
    generate.interview(library.workspace, session, {"shape": 28})
    first = pair(library, session, root)
    assert values(first, "shape") == (28, 28)
    assert values(first, "density") == (10, 10)
    assert raw_settled(library, session)["settled"]["density"]["fixed"] is True

    # Pin in reverse order. The second tile on the board still wins.
    generate.moodboard(library.library, library.workspace, session, pin="shape-2")
    generate.moodboard(library.library, library.workspace, session, pin="shape-1")
    assert values(pair(library, session, root), "shape") == (21.6, 21.6)
    generate.moodboard(library.library, library.workspace, session, remove="shape-2")
    assert values(pair(library, session, root), "shape") == (2.4, 2.4)
    generate.moodboard(library.library, library.workspace, session, remove="shape-1")
    assert values(pair(library, session, root), "shape") == (28, 28)
    generate.interview(library.workspace, session, {"shape": 12})
    assert values(pair(library, session, root), "shape") == (12, 12)


def test_workbench_rejects_the_old_form_before_reopening_after_an_interview(app, library):
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    response = request(app, f"/generate/{session}/pair")
    assert response["status"] == 200, response["body"]
    page = Document(response["body"])
    form, = [form for form in page.all("form") if form.all("input", name="pair", value=first["pair"])]
    assert form.all("button", name="choice", value="A")
    body = urlencode({"pair": first["pair"], "choice": "A"}).encode()

    generate.interview(library.workspace, session, {"shape": 28})
    response = request(app, form.attrs["action"], "POST", body, "application/x-www-form-urlencoded")
    assert response["status"] == 400
    assert log_bytes(root) == b""

    refreshed = pair(library, session, root)
    assert refreshed["round"] == first["round"] == 1
    assert refreshed["pair"] != first["pair"]
    assert values(refreshed, "shape") == (28, 28)
    for side in ("a", "b"):
        assert refreshed[side]["hash"] != first[side]["hash"]
        assert radius(library, session, refreshed[side]) == "28px"
    assert pair(library, session, root) == refreshed
    assert log_bytes(root) == b""


def test_starting_value_changes_even_when_the_compared_endpoints_are_clamped(library):
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert "value-contrast" in first["dimensions"]
    # Both 0.8 and 0.9 produce the same upper-bounded interval. The center still changed.
    generate.interview(library.workspace, session, {"value-contrast": 0.9})
    assert_rejected(library, session, root, first, "neither")
    replacement = pair(library, session, root)
    assert replacement["round"] == 1 and replacement["pair"] != first["pair"]
    assert values(replacement, "value-contrast") == values(first, "value-contrast")
    assert pair(library, session, root) == replacement


def before_choice_lock(monkeypatch, root, update):
    flock = fcntl.flock
    lock = (root / "choices.lock").resolve()

    def finish_update(stream, operation):
        if stream.name == str(lock) and operation == fcntl.LOCK_EX:
            monkeypatch.setattr(fcntl, "flock", flock)
            update()
        return flock(stream, operation)

    monkeypatch.setattr(fcntl, "flock", finish_update)


def test_first_answer_rechecks_interview_values_under_the_choice_lock(library, monkeypatch):
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)

    def answer_interview():
        generate.interview(library.workspace, session, {"shape": 28})

    before_choice_lock(monkeypatch, root, answer_interview)
    with pytest.raises(ValueError):
        generate.choose(library.workspace, session, first["pair"], "A")
    assert read_json(root / "session.json")["interview"]["shape"] == 28
    assert log_bytes(root) == b""


def test_first_answer_rechecks_the_pin_under_the_choice_lock(library, monkeypatch):
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)

    def pin_shape():
        generate.moodboard(library.library, library.workspace, session, pin="shape-2")

    before_choice_lock(monkeypatch, root, pin_shape)
    with pytest.raises(ValueError):
        generate.choose(library.workspace, session, first["pair"], "B")
    assert log_bytes(root) == b""
    assert values(pair(library, session, root), "shape") == (21.6, 21.6)


def test_pinning_then_removing_shape_refreshes_round_one_without_a_choice(library):
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert values(first, "shape") == (12, 12)
    generate.moodboard(library.library, library.workspace, session, pin="shape-2")
    pinned = pair(library, session, root)
    assert pinned["pair"] != first["pair"]
    assert values(pinned, "shape") == (21.6, 21.6)
    assert log_bytes(root) == b""
    generate.moodboard(library.library, library.workspace, session, remove="shape-2")
    removed = pair(library, session, root)
    assert removed["pair"] != pinned["pair"]
    assert values(removed, "shape") == (12, 12)
    assert first["round"] == pinned["round"] == removed["round"] == 1
    assert log_bytes(root) == b""


@pytest.mark.parametrize("action", ["pin", "remove"])
def test_stale_first_answer_after_a_pin_change_is_rejected_before_reopening(library, action):
    session, root, _ = start(library, BRIEF)
    if action == "remove":
        generate.moodboard(library.library, library.workspace, session, pin="shape-2")
    first = pair(library, session, root)
    generate.moodboard(library.library, library.workspace, session, **{action: "shape-2"})
    assert_rejected(library, session, root, first, "B")
    assert log_bytes(root) == b""


def test_refresh_preserves_the_chosen_hue_and_counts_only_answered_rounds(library):
    with (library.project / "kinbase-design.toml").open("a") as config:
        config.write("\n[generate]\nround_cap = 2\n")
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    b = choose(library, session, root, first, "B")
    history = log_bytes(root)
    second = pair(library, session, root)
    assert second["round"] == 2
    generate.interview(library.workspace, session, {"density": 14, "hue-family": 90})
    refreshed = pair(library, session, root)
    assert not refreshed.get("done")
    assert refreshed["round"] == 2 and refreshed["pair"] != second["pair"]
    assert values(refreshed, "density") == (14, 14)
    assert values(refreshed, "hue-family") == (245, 245)
    assert log_bytes(root) == history
    last = choose(library, session, root, refreshed, "A")
    assert pair(library, session, root).get("done") is True
    assert log_bytes(root).startswith(history)
    assert log_records(root) == [b, last]


def test_repeated_replacements_retain_only_history_and_the_current_offer(library):
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    a = choose(library, session, root, first, "A")
    choose(library, session, root, first, "neither", supersedes=a["id"])
    history = log_bytes(root)
    previous = pair(library, session, root)
    for shape in (28, 0, 12):
        generate.interview(library.workspace, session, {"shape": shape})
        current = pair(library, session, root)
        assert current["round"] == 2 and current["pair"] != previous["pair"]
        assert values(current, "shape") == (shape, shape)
        assert read_json(root / "session.json")["pairs"] == {first["pair"]: first, current["pair"]: current}
        assert pair(library, session, root) == current
        assert_rejected(library, session, root, previous, "A")
        assert log_bytes(root) == history
        previous = current
    choose(library, session, root, previous, "B")
    assert log_bytes(root).startswith(history)


def test_replacement_fits_a_session_full_of_stale_unanswered_offers(library):
    session, root, _ = start(library, BRIEF)
    generate.interview(library.workspace, session, {"value-contrast": 0.800001})
    first = pair(library, session, root)
    path = root / "session.json"
    state = read_json(path)

    # Older sessions can contain many distinct centers with identical clamped endpoints.
    # Each six-place center and generated pair id takes the same space on disk.
    def add_stale(index):
        key = f"pair-{index:016x}"
        center = (800001 + 10 * index) / 1000000
        starting = {**first["starting_values"], "value-contrast": center}
        state["pairs"][key] = {**first, "pair": key, "starting_values": starting}

    def encoded():
        return (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode()

    limit = 4 * 1024 * 1024
    size = len(encoded())
    add_stale(1)
    cost = len(encoded()) - size
    for index in range(2, (limit - size) // cost + 1):
        add_stale(index)
    path.write_bytes(encoded())
    assert 0 <= limit - path.stat().st_size < cost

    generate.interview(library.workspace, session, {"value-contrast": 0.900001})
    current = pair(library, session, root)
    assert current["round"] == 1 and current["pair"] != first["pair"]
    assert values(current, "value-contrast") == values(first, "value-contrast")
    assert read_json(path)["pairs"] == {current["pair"]: current}
    assert log_bytes(root) == b""
    assert pair(library, session, root) == current
    choose(library, session, root, current, "A")


def test_an_interview_change_masked_by_a_choice_reuses_the_current_offer(library):
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    choose(library, session, root, first, "B")
    second = pair(library, session, root)
    assert values(second, "hue-family") == (245, 245)
    generate.interview(library.workspace, session, {"hue-family": 90})
    assert pair(library, session, root) == second
    choose(library, session, root, second, "A")


def test_pair_publication_preserves_interview_and_pin_completed_before_lock(library, monkeypatch):
    session, root, _ = start(library, BRIEF)

    def update_preferences():
        generate.interview(library.workspace, session, {"density": 14})
        generate.moodboard(library.library, library.workspace, session, pin="shape-2")

    before_choice_lock(monkeypatch, root, update_preferences)
    generate.pair(library.library, library.workspace, session)
    current = pair(library, session, root)
    assert values(current, "density") == (14, 14)
    assert values(current, "shape") == (21.6, 21.6)
    assert log_bytes(root) == b""


def test_interview_save_preserves_a_pair_answered_before_lock(library, monkeypatch):
    session, root, _ = start(library, BRIEF)
    answers = []

    def answer_pair():
        offered = generate.pair(library.library, library.workspace, session)
        answers.append(generate.choose(library.workspace, session, offered["pair"], "B"))

    before_choice_lock(monkeypatch, root, answer_pair)
    generate.interview(library.workspace, session, {"density": 14})
    answer, = answers
    assert log_records(root) == [answer]
    assert answer["pair"] in read_json(root / "session.json")["pairs"]
    second = pair(library, session, root)
    assert second["round"] == 2
    assert values(second, "density") == (14, 14)
    assert values(second, "hue-family") == (245, 245)


@pytest.mark.parametrize("writer", ["moodboard", "derive"])
def test_session_writer_cannot_lose_a_concurrent_replacement_and_answer(library, kinbase_seam,
                                                                      monkeypatch, writer):
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    a = choose(library, session, root, first, "A")
    abandoned = pair(library, session, root)
    assert abandoned["round"] == 2
    b = choose(library, session, root, first, "B", supersedes=a["id"])
    history = log_bytes(root)

    if writer == "moodboard":
        module, name = generate, "materialize"
    else:
        set_facts(kinbase_seam, **{"design/brand": suggestion({"shape": 26})})
        module, name = import_module("kinbase_design.generate.derive"), "write_draft"
    original = getattr(module, name)
    flock = fcntl.flock
    attempts = []

    def answer_replacement():
        replacement = generate.pair(library.library, library.workspace, session)
        assert replacement["round"] == 2 and replacement["pair"] != abandoned["pair"]
        return generate.choose(library.workspace, session, replacement["pair"], "A")

    def nonblocking(stream, operation):
        return flock(stream, operation | fcntl.LOCK_NB)

    def during_creation(*args, **kwargs):
        # Interleave once, after the writer has read the session but before its final save.
        monkeypatch.setattr(module, name, original)
        with monkeypatch.context() as patch:
            patch.setattr(fcntl, "flock", nonblocking)
            try:
                attempts.append(answer_replacement())
            except BlockingIOError:
                attempts.append(None)
        return original(*args, **kwargs)

    monkeypatch.setattr(module, name, during_creation)
    if writer == "moodboard":
        generate.moodboard(library.library, library.workspace, session, pin="shape-2")
    else:
        retained_draft(library, session, monkeypatch)
    answer, = attempts
    if answer is None:
        answer = answer_replacement()

    assert log_bytes(root).startswith(history)
    records = log_records(root)
    assert records == [a, b, answer]
    state = read_json(root / "session.json")
    for record in records:
        assert record["pair"] in state["pairs"]
        offered = state["pairs"][record["pair"]]
        assert record["round"] == offered["round"]
        for side in ("a", "b"):
            assert record[side] == offered[side]["hash"]
    resolved = settled(library, session, root)["settled"]
    assert resolved["hue-family"] == {"value": 245, "choices": [b["id"]]}
    assert resolved["saturation"] == {"value": 0.45, "choices": [answer["id"]]}
    if writer == "moodboard":
        tile, = [item for item in state["moodboard"] if item["id"] == "shape-2"]
        assert tile["pinned"] and not tile["removed"]
    else:
        assert state["draft"] == "reading-room"
        assert values(pair(library, session, root), "shape") == (26, 26)
