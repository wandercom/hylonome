"""A mapping proposal shows the exact text to sign, and sync says why a fact certified nothing.

Oracle: the change's own ticket, the public command output and hand-authored facts. The
Kinbase stand-in reports what it is told; it is no evidence of real authority resolution.

Falsifiers: sign-ready text with a sentence around it or a token nobody chose; a field that
is missing when Kinbase is away; a fact that is skipped without a word; an entry for a fact
that did supply a mapping; a crash on a fact without an id or on an older snapshot file.
"""

import json

import pytest

from tests.m4_kinbase_support import (calls, configure, fact, kinbase_seam, machine_fact,  # noqa: F401 (fixture)
                                      set_facts, update_responses)
from tests.support import FIXTURES

CORPUS = "fixture"
BRAND, DANGER, SIZE = "css.text-brand", "css.text-danger", "css.text-size-title"
# The reviewer accepts two candidates and corrects one.
CHOICES = {BRAND: {"property": "color", "emphasis": "primary"},
           DANGER: {"property": "color", "emphasis": "muted"},
           SIZE: {"property": "font-size", "role": "title"}}
MANUAL = "Authoritative standard: not machine-applicable — apply manually"


def meaning(library, *args, **kwargs):
    return library.json("meaning", *args, cwd=library.project, **kwargs)


@pytest.fixture
def corpus(library):
    artifact = library.json("import-artifact", "--file", FIXTURES / "meaning" / "tokens.css", "--kind", "css")["artifact"]
    return meaning(library, "discover", "--corpus", CORPUS, "--from", artifact)


@pytest.fixture
def one_standard(library, kinbase_seam):  # noqa: F811
    """One configured standard, so that an empty list means that nothing was left out."""
    standards(library, kinbase_seam, brand="design/brand")
    update_responses(kinbase_seam.directory, submit={"decision": {"candidate_id": "candidate-1", "status": "pending"}})
    return kinbase_seam


def standards(library, seam, **keys):
    configure(library, seam.directory / "kinbase", seam.repo, standard_keys=keys, direction_keys={"brand": "design/direction"})


def choose_all(library):
    for subject in (BRAND, SIZE):
        meaning(library, "choose", CORPUS, subject, "--author", "Reviewer", "--accept")
    meaning(library, "choose", CORPUS, DANGER, "--author", "Reviewer", "--property", "color", "--emphasis", "muted")
    # A gap is a decision too, but there is nothing in it to sign.
    meaning(library, "choose", CORPUS, "css.text-primary", "--author", "Reviewer", "--gap", "Decorative only")


def signed(mappings, corpus=CORPUS):
    return json.dumps({"kinbase-design": {"mappings": {corpus: mappings}}})


def saved_receipt(library, proposal):
    return json.loads((library.workspace / "kinbase-receipts" / (proposal["id"] + ".json")).read_text(encoding="utf-8"))


def snapshot_file(library):
    return library.workspace / "meaning" / CORPUS / "certified.json"


def statuses(result):
    return {item["subject"]: item["status"] for item in result["mappings"]}


def without_statement(document):
    return {key: value for key, value in document.items() if key != "statement"}


def assert_unapplied(library, result, expected):
    """The command, the snapshot file and a later `show` all say the same."""
    assert result["unapplied"] == expected
    assert json.loads(snapshot_file(library).read_text(encoding="utf-8"))["unapplied"] == expected
    assert meaning(library, "show", CORPUS)["unapplied"] == expected


# Done 1 and 2: the text to sign.

def test_the_statement_is_exactly_the_chosen_mappings_and_is_inside_the_sent_text(library, corpus, one_standard):
    choose_all(library)
    proposal = meaning(library, "propose", CORPUS, "--author", "Reviewer")
    assert isinstance(proposal["statement"], str)
    assert json.loads(proposal["statement"]) == {"kinbase-design": {"mappings": {CORPUS: CHOICES}}}
    # Everything that the answer held before is still there.
    assert proposal["id"].startswith("meaning-") and proposal["corpus"] == CORPUS
    assert proposal["proposed"] == sorted(CHOICES)
    assert proposal["submission"]["status"] == "received"
    assert proposal["submission"]["receipt"] == {"candidate_id": "candidate-1", "status": "pending"}
    sent, = [call["argv"] for call in calls(one_standard.directory) if call["executable"] == "kin"]
    assert ("Kinbase Design meaning-mapping proposal (agent provenance), reviewer Reviewer: " + proposal["statement"]) in sent
    receipt = saved_receipt(library, proposal)
    assert receipt["statement"] == proposal["statement"]
    assert without_statement(receipt) == without_statement(proposal["submission"])


def test_the_statement_holds_only_the_requested_subjects(library, corpus, one_standard):
    choose_all(library)
    proposal = meaning(library, "propose", CORPUS, "--author", "Reviewer", "--subject", DANGER)
    assert json.loads(proposal["statement"]) == {"kinbase-design": {"mappings": {CORPUS: {DANGER: CHOICES[DANGER]}}}}


@pytest.mark.parametrize("failure, status", [
    ("not configured", "not sent (Kinbase unavailable)"),
    ("not initialized", "not sent (Kinbase unavailable)"),
    ("submission refused", "not sent (Kinbase command failed)"),
])
def test_the_statement_is_there_when_nothing_was_sent(library, corpus, request, failure, status):
    if failure != "not configured":
        seam = request.getfixturevalue("one_standard")
        update_responses(seam.directory, **({"submit": {}} if failure == "submission refused" else
                                            {"fsck": {"exit_code": 1, "stdout": {"ok": False}}}))
    choose_all(library)
    proposal = meaning(library, "propose", CORPUS, "--author", "Reviewer")
    assert proposal["submission"]["status"] == status
    assert json.loads(proposal["statement"]) == {"kinbase-design": {"mappings": {CORPUS: CHOICES}}}
    receipt = saved_receipt(library, proposal)
    assert receipt["statement"] == proposal["statement"]
    assert receipt["status"] == status


# Done 3 and 4: what signing it does.

def test_signing_the_statement_certifies_every_chosen_token(library, corpus, one_standard):
    choose_all(library)
    statement = meaning(library, "propose", CORPUS, "--author", "Reviewer")["statement"]
    set_facts(one_standard, **{"design/brand": fact(statement, identity="fact-signed")})
    synced = meaning(library, "sync", CORPUS)
    certified = {item["subject"]: (item["meaning"], item["authority"])
                 for item in synced["mappings"] if item["status"] == "certified"}
    assert certified == {subject: (wanted, "kinbase:fact-signed") for subject, wanted in CHOICES.items()}
    assert synced["rejected"] == synced["conflicts"] == []
    assert_unapplied(library, synced, [])


@pytest.mark.parametrize("around", [
    "{sent}", "Signed as proposed. {statement}", "{statement} Agreed.", "```json\n{statement}\n```",
], ids=["sent-text", "sentence-before", "sentence-after", "fenced"])
def test_a_sentence_around_the_statement_certifies_nothing_and_says_so(library, corpus, one_standard, around):
    choose_all(library)
    statement = meaning(library, "propose", CORPUS, "--author", "Reviewer")["statement"]
    sent, = [item for call in calls(one_standard.directory) if call["executable"] == "kin"
             for item in call["argv"] if statement in item]
    text = around.replace("{sent}", sent).replace("{statement}", statement)
    set_facts(one_standard, **{"design/brand": fact(text, identity="fact-prose")})
    synced = meaning(library, "sync", CORPUS)
    assert synced["counts"]["certified"] == 0 and synced["certification"] == "current"
    assert synced["rejected"] == []
    assert_unapplied(library, synced, [{"scope": "brand", "key": "design/brand", "state": "current",
                                        "fact_id": "fact-prose", "message": MANUAL}])


# Done 5: every reason a fact is not fixed.

MAPPED = signed({BRAND: CHOICES[BRAND]})


@pytest.mark.parametrize("answer, state, fact_id, message", [
    (fact(MAPPED, scope="another-brand"), "current", "fact-design-hue", "Outside configured scope — no value applied"),
    (fact(MAPPED, standing="prevalent"), "current", "fact-design-hue", "Suggestion — not a fixed input"),
    ({**fact(MAPPED), "trusted": False}, "current", "fact-design-hue", "Untrusted projection — no value applied"),
    (fact(MAPPED, state="conflict"), "conflict", "fact-design-hue", "Conflict — no value applied"),
    ({**fact(MAPPED, state="conflict"), "current": None}, "conflict", None, "Conflict — no value applied"),
    ({"state": "unknown", "trusted": True, "unknowns": [], "current": None}, "unknown", None, "No current fact"),
    ({"state": "current", "trusted": True, "unknowns": [], "current": None}, "current", None, "Unknown"),
    (fact(MAPPED, identity=None), "current", None, "Authoritative standard: missing usable fact id — apply manually"),
], ids=["out-of-scope", "lower-standing", "untrusted", "conflict", "conflict-without-a-fact", "unknown",
        "current-without-a-fact", "no-fact-id"])
def test_a_fact_that_is_not_fixed_gives_one_entry_and_certifies_nothing(library, corpus, one_standard, answer,
                                                                        state, fact_id, message):
    set_facts(one_standard, **{"design/brand": answer})
    synced = meaning(library, "sync", CORPUS)
    assert synced["counts"]["certified"] == 0
    assert synced["rejected"] == synced["conflicts"] == []
    assert_unapplied(library, synced, [{"scope": "brand", "key": "design/brand", "state": state,
                                        "fact_id": fact_id, "message": message}])


# Done 6: a fixed fact that holds nothing for this corpus.

@pytest.mark.parametrize("answer", [
    machine_fact(dimensions={"hue-family": 200}, identity="fact-fixed"),
    fact(signed({BRAND: CHOICES[BRAND]}, corpus="another"), identity="fact-fixed"),
    fact(signed({}), identity="fact-fixed"),
], ids=["dimensions-only", "another-corpus", "empty-for-this-corpus"])
def test_a_fixed_fact_without_mappings_for_this_corpus_says_so(library, corpus, one_standard, answer):
    set_facts(one_standard, **{"design/brand": answer})
    synced = meaning(library, "sync", CORPUS)
    assert synced["counts"]["certified"] == 0 and synced["rejected"] == []
    assert_unapplied(library, synced, [{"scope": "brand", "key": "design/brand", "state": "current",
                                        "fact_id": "fact-fixed", "message": "Holds no mappings for corpus " + CORPUS}])


# What must not be in the list.

@pytest.mark.parametrize("mappings, certified", [
    ({DANGER: {"property": "color", "emphasis": "loud"}, "css.absent": {"property": "color"}}, 0),
    ({DANGER: {"property": "color", "emphasis": "loud"}, BRAND: CHOICES[BRAND]}, 1),
], ids=["all-refused", "some-refused"])
def test_refused_mappings_stay_in_rejected_only(library, corpus, one_standard, mappings, certified):
    set_facts(one_standard, **{"design/brand": fact(signed(mappings), identity="fact-refused")})
    synced = meaning(library, "sync", CORPUS)
    assert synced["counts"]["certified"] == certified
    assert {item["subject"] for item in synced["rejected"]} == set(mappings) - {BRAND}
    assert all(item["fact_id"] == "fact-refused" and item["message"] for item in synced["rejected"])
    assert_unapplied(library, synced, [])


def test_facts_that_disagree_stay_in_conflicts_only(library, corpus, one_standard):
    standards(library, one_standard, brand="design/brand", rhythm="design/rhythm")
    set_facts(one_standard, **{
        "design/brand": fact(signed({BRAND: {"property": "color", "emphasis": "primary"}}), identity="fact-1"),
        "design/rhythm": fact(signed({BRAND: {"property": "color", "emphasis": "muted"}}), identity="fact-2", scope="rhythm")})
    synced = meaning(library, "sync", CORPUS)
    assert synced["conflicts"] == [BRAND] and synced["counts"]["certified"] == 0
    assert_unapplied(library, synced, [])


def test_entries_are_ordered_by_scope_and_leave_out_direction_and_applied_facts(library, corpus, one_standard):
    standards(library, one_standard, zeta="design/one", brand="design/brand", alpha="design/two", middle="design/three")
    set_facts(one_standard, **{
        "design/one": fact("Prefer calm pages.", identity="fact-z", scope="zeta"),
        "design/brand": fact(MAPPED, identity="fact-b"),
        "design/two": fact(signed({}, corpus="another"), identity="fact-a", scope="alpha"),
        "design/three": one_standard.explanations["design/brand"],
        "design/direction": fact("Use the quiet language.", identity="fact-direction")})
    synced = meaning(library, "sync", CORPUS)
    assert statuses(synced)[BRAND] == "certified"
    assert_unapplied(library, synced, [
        {"scope": "alpha", "key": "design/two", "state": "current", "fact_id": "fact-a",
         "message": "Holds no mappings for corpus " + CORPUS},
        {"scope": "middle", "key": "design/three", "state": "unknown", "fact_id": None, "message": "No current fact"},
        {"scope": "zeta", "key": "design/one", "state": "current", "fact_id": "fact-z", "message": MANUAL}])


def test_the_list_is_replaced_on_every_sync_and_empty_when_kinbase_is_away(library, corpus, one_standard):
    set_facts(one_standard, **{"design/brand": fact("Prefer calm pages.", identity="fact-prose")})
    assert len(meaning(library, "sync", CORPUS)["unapplied"]) == 1
    set_facts(one_standard, **{"design/brand": fact(MAPPED, identity="fact-signed")})
    assert_unapplied(library, meaning(library, "sync", CORPUS), [])
    set_facts(one_standard, **{"design/brand": fact("Prefer calm pages.", identity="fact-prose")})
    assert len(meaning(library, "sync", CORPUS)["unapplied"]) == 1
    update_responses(one_standard.directory, fsck={"exit_code": 1, "stdout": {"ok": False, "message": "Repository not initialized"}})
    away = meaning(library, "sync", CORPUS)
    assert away["certification"].startswith("unknown (Kinbase unavailable") and away["counts"]["certified"] == 0
    assert_unapplied(library, away, [])


# Done 7: snapshots from before the list, and no snapshot at all.

def test_a_snapshot_from_before_the_list_still_shows(library, corpus, one_standard):
    assert meaning(library, "show", CORPUS)["unapplied"] == []  # never synced
    set_facts(one_standard, **{"design/brand": fact(MAPPED, identity="fact-signed")})
    meaning(library, "sync", CORPUS)
    path = snapshot_file(library)
    old = json.loads(path.read_text(encoding="utf-8"))
    del old["unapplied"]
    path.write_text(json.dumps(old), encoding="utf-8")
    shown = meaning(library, "show", CORPUS)
    assert shown["unapplied"] == []
    assert shown["certification"] == "current" and statuses(shown)[BRAND] == "certified"
