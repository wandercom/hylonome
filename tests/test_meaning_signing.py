"""What a proposer signs, and why a signed standards fact can certify nothing (B19).

Written by the Coder beside the implementation. The Kinbase stand-in reports the facts
each test gives it; it is not evidence of real authority resolution.
"""

import json

import pytest

from kinbase_design import kinbase
from tests.m4_kinbase_support import calls, fact, kinbase_seam, machine_fact, set_facts, update_responses  # noqa: F401 (fixture)
from tests.support import FIXTURES

CORPUS = "fixture"
CHOSEN = {"css.text-brand": {"property": "color", "emphasis": "primary"},
          "css.text-danger": {"property": "color", "emphasis": "attention"}}


def meaning(library, *args, **kwargs):
    return library.json("meaning", *args, cwd=library.project, **kwargs)


@pytest.fixture
def corpus(library):
    artifact = library.json("import-artifact", "--file", FIXTURES / "meaning" / "tokens.css", "--kind", "css")["artifact"]
    meaning(library, "discover", "--corpus", CORPUS, "--from", artifact)
    for subject in CHOSEN:
        meaning(library, "choose", CORPUS, subject, "--author", "Reviewer", "--accept")


def propose(library):
    return meaning(library, "propose", CORPUS, "--author", "Reviewer")


def receipt(library, proposal):
    return json.loads((library.workspace / "kinbase-receipts" / (proposal["id"] + ".json")).read_text())


def snapshot(library):
    return library.workspace / "meaning" / CORPUS / "certified.json"


def test_the_statement_is_returned_and_kept_when_nothing_can_be_sent(library, corpus):
    proposal = propose(library)
    assert proposal["submission"]["status"] == "not sent (Kinbase unavailable)"
    assert json.loads(proposal["statement"]) == {"kinbase-design": {"mappings": {CORPUS: CHOSEN}}}
    assert receipt(library, proposal) == {**proposal["submission"], "statement": proposal["statement"]}


def test_signing_the_statement_certifies_and_signing_the_sent_text_says_why_not(library, corpus, kinbase_seam):
    update_responses(kinbase_seam.directory, submit={"decision": {"status": "pending"}})
    proposal = propose(library)
    sent = next(call["argv"] for call in calls(kinbase_seam.directory) if call["executable"] == "kin")
    text = next(argument for argument in sent if proposal["statement"] in argument)
    assert text != proposal["statement"]
    assert receipt(library, proposal)["statement"] == proposal["statement"]

    set_facts(kinbase_seam, **{"design/brand": fact(text, identity="fact-text"),
                              "design/rhythm": machine_fact(dimensions={"hue-family": 150}, scope="rhythm", identity="fact-hue")})
    synced = meaning(library, "sync", CORPUS)
    assert synced["counts"]["certified"] == 0 and synced["rejected"] == []
    assert synced["unapplied"] == [
        {"scope": "brand", "key": "design/brand", "state": "current", "fact_id": "fact-text",
         "message": "Authoritative standard: not machine-applicable — apply manually"},
        {"scope": "rhythm", "key": "design/rhythm", "state": "current", "fact_id": "fact-hue",
         "message": "Holds no mappings for corpus " + CORPUS}]
    assert meaning(library, "show", CORPUS)["unapplied"] == synced["unapplied"]
    assert json.loads(snapshot(library).read_text())["unapplied"] == synced["unapplied"]

    set_facts(kinbase_seam, **{"design/brand": fact(proposal["statement"], identity="fact-json")})
    synced = meaning(library, "sync", CORPUS)
    assert synced["counts"]["certified"] == len(CHOSEN)
    assert [entry["scope"] for entry in synced["unapplied"]] == ["rhythm"]


@pytest.mark.parametrize("options, state, message", [
    ({"scope": "another-brand"}, "current", "Outside configured scope"),
    ({"standing": "prevalent"}, "current", "Suggestion"),
    ({"trusted": False}, "current", "Untrusted projection"),
    ({"state": "conflict"}, "conflict", "Conflict"),
])
def test_a_fact_that_is_not_fixed_gives_its_reason(library, corpus, kinbase_seam, options, state, message):
    trusted = options.pop("trusted", True)
    statement = json.dumps({"kinbase-design": {"mappings": {CORPUS: CHOSEN}}})
    set_facts(kinbase_seam, **{"design/brand": {**fact(statement, identity="fact-1", **options), "trusted": trusted}})
    synced = meaning(library, "sync", CORPUS)
    assert synced["counts"]["certified"] == 0
    brand, rhythm = synced["unapplied"]
    assert (brand["key"], brand["state"], brand["fact_id"]) == ("design/brand", state, "fact-1")
    assert brand["message"].startswith(message)
    # The other key has no fact. A direction key is not a standard and is not listed.
    assert rhythm == {"scope": "rhythm", "key": "design/rhythm", "state": "unknown", "fact_id": None, "message": "No current fact"}


def test_mappings_refused_one_by_one_stay_in_rejected(library, corpus, kinbase_seam):
    statement = json.dumps({"kinbase-design": {"mappings": {CORPUS: {"css.absent": {"property": "color"}}}}})
    set_facts(kinbase_seam, **{"design/brand": fact(statement)})
    synced = meaning(library, "sync", CORPUS)
    assert [item["subject"] for item in synced["rejected"]] == ["css.absent"]
    assert [entry["scope"] for entry in synced["unapplied"]] == ["rhythm"]


def test_unreachable_kinbase_and_an_older_snapshot_list_nothing(library, corpus):
    assert meaning(library, "show", CORPUS)["unapplied"] == []
    assert meaning(library, "sync", CORPUS)["unapplied"] == []
    record = json.loads(snapshot(library).read_text())
    del record["unapplied"]
    snapshot(library).write_text(json.dumps(record))
    assert meaning(library, "show", CORPUS)["unapplied"] == []


def test_entries_are_ordered_by_scope_then_key(library, corpus, monkeypatch):
    from kinbase_design.meaning import graph
    from kinbase_design.vocabulary import load
    entry = {"kind": "standards", "state": "unknown", "current": None, "fixed": False, "application": "Unknown"}
    facts = [{**entry, "scope": scope, "key": key} for scope, key in (("b", "z"), ("b", "a"), ("a", "m"))]
    monkeypatch.setattr(kinbase, "status", lambda library: {"connected": True, "reason": None, "facts": facts})
    synced = graph.sync(library.library, library.workspace, load(library.library), CORPUS)
    assert [(item["scope"], item["key"]) for item in synced["unapplied"]] == [("a", "m"), ("b", "a"), ("b", "z")]
