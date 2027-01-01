"""A hand-off and the viewer say whether exactly this version was signed off; nothing is stopped by it.

Written with the implementation, so this is not the independent Tester's evidence. The Kinbase
stand-in reports the facts each test gives it; it is not evidence of a real authority's answer.
"""
from html import unescape
import json
import sys
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

from kinbase_design import kinbase
from kinbase_design.workbench import create_app
from tests.factory_task_support import directive_document, prepare_handoff, task_cli
from tests.m4_kinbase_support import calls, configure, fact, kinbase_seam, set_facts, update_responses  # noqa: F401 (fixture)
from tests.m4_support import git
from tests.support import request
from tests.test_m4_apply import find_handoff
from tests.test_versions_assets import expected_hash

KEY = "design/direction"
OTHER = "tidal@" + "0" * 64


def signed(reference, **options):
    return fact(json.dumps({"kinbase-design": {"direction": reference}}), **{"identity": "fact-direction", **options})


@pytest.fixture
def case(library, language, kinbase_seam, monkeypatch):
    """The configured stand-in, for the command line and for the workbench in this process."""
    update_responses(kinbase_seam.directory, submit={"decision": {"status": "pending"}})
    monkeypatch.chdir(library.project)
    monkeypatch.setenv("PATH", library.command_env["PATH"])
    app = create_app(library.library, library.workspace)
    return SimpleNamespace(library=library, language=language, seam=kinbase_seam, app=app,
                           reference="tidal@" + expected_hash(language))


def answer(case):
    return kinbase.sign_off(case.library.library, case.reference)


def viewer(case, target="/languages/tidal"):
    response = request(case.app, target)
    assert response["status"] == 200
    return unescape(response["body"].decode())


def test_the_signed_statement_reaches_the_record_the_task_the_directive_and_the_viewer(case, tmp_path):
    response = request(case.app, "/languages/tidal/propose", "POST", urlencode({"scope": "brand"}).encode(),
                       "application/x-www-form-urlencoded")
    page = viewer(case, response["headers"]["Location"])
    receipt = json.loads(next((case.library.workspace / "kinbase-receipts").glob("proposal-*.json")).read_text())
    statement = receipt["statement"]
    assert json.loads(statement) == {"kinbase-design": {"direction": case.reference}}
    assert "Sign exactly this text:" in page and f"<pre>{statement}</pre>" in page
    assert "This version: not-signed. " in page

    set_facts(case.seam, **{KEY: fact(statement, identity="fact-direction")})
    handoff = prepare_handoff(case.library, case.language, tmp_path)
    recorded = json.loads((handoff.bundle / "handoff.json").read_text())["sign_off"]
    assert recorded == {"state": "signed-off", "language": case.reference, "message": recorded["message"],
                        "facts": [{"scope": "brand", "key": KEY, "fact_id": "fact-direction", "language": case.reference}],
                        "reasons": []}
    assert "fact-direction" in recorded["message"]
    line = "Sign-off: `signed-off`. " + recorded["message"]
    task = (handoff.bundle / "TASK.md").read_text().splitlines()
    assert task[task.index(line) - 1] == f"Language: `{case.reference}`"
    assert f"This version: signed-off. {recorded['message']}" in viewer(case)

    # The factory gets the recorded answer, whatever Kinbase would say by now.
    set_facts(case.seam, **{KEY: signed(OTHER)})
    task_cli(handoff, "run", dry=True)
    _, payload, prose = directive_document(handoff.bundle / "directive.md")
    assert payload["sign_off"] == recorded and line in prose.splitlines()


def test_an_edit_after_the_sign_off_is_another_version_and_the_old_record_stays(case, tmp_path):
    set_facts(case.seam, **{KEY: signed(case.reference)})
    first = prepare_handoff(case.library, case.language, tmp_path, branch=False)
    before = (first.bundle / "handoff.json").read_bytes()
    case.language["style"]["color"]["paper"]["$value"] = "#fefefe"
    case.library.write(case.language)
    assert "This version: other-version. " in viewer(case)
    known = set((case.library.workspace / "handoffs").glob("*/TASK.md"))
    case.library.cli("apply", "tidal", "--site", first.repo, "--adapter", "generic", cwd=case.library.project)
    second = json.loads((find_handoff(case.library, known) / "handoff.json").read_text())
    assert second["sign_off"]["state"] == "other-version"
    assert second["sign_off"]["facts"][0]["language"] == case.reference != second["language"]
    assert (first.bundle / "handoff.json").read_bytes() == before


def test_a_sentence_is_still_current_direction_and_never_a_sign_off(case):
    set_facts(case.seam, **{KEY: fact(f"Use {case.reference} for brand.")})
    page = viewer(case)
    assert "Direction: current" in page and "This version: not-signed. " in page
    assert "not in the signed form" in answer(case)["message"]


@pytest.mark.parametrize("name, build", [
    ("untrusted", lambda ref: {**signed(ref), "trusted": False}),
    ("trust not stated", lambda ref: {k: v for k, v in signed(ref).items() if k != "trusted"}),
    ("lower standing", lambda ref: signed(ref, standing="suggestion")),
    ("outside the scope", lambda ref: signed(ref, scope="elsewhere")),
    ("extra key", lambda ref: fact(json.dumps({"kinbase-design": {"direction": ref, "values": {}}}))),
    ("extra outer key", lambda ref: fact(json.dumps({"kinbase-design": {"direction": ref}, "note": ""}))),
    ("repeated key", lambda ref: fact('{"kinbase-design": {"direction": "%s", "direction": "%s"}}' % (OTHER, ref))),
    ("text after it", lambda ref: fact(json.dumps({"kinbase-design": {"direction": ref}}) + " no")),
    ("upper-case hash", lambda ref: signed("tidal@" + "A" * 64)),
    ("another language", lambda ref: signed("harbor@" + "0" * 64)),
    ("no text", lambda ref: fact(None)),
])
def test_a_fact_that_does_not_count_is_not_signed_and_says_why(case, name, build):
    set_facts(case.seam, **{KEY: build(case.reference)})
    result = answer(case)
    assert (result["state"], result["facts"]) == ("not-signed", [])
    assert "scope brand: " in result["message"] and "\n" not in result["message"]
    assert kinbase.recorded_sign_off(json.loads(json.dumps(result)), case.reference) == result


def test_whitespace_in_the_signed_object_does_not_matter(case):
    set_facts(case.seam, **{KEY: fact(json.dumps({"kinbase-design": {"direction": case.reference}}, indent=2) + "\n")})
    assert answer(case)["state"] == "signed-off"


def test_two_scopes_are_both_listed_in_order_and_one_exact_fact_is_enough(case):
    configure(case.library, case.seam.directory / "kinbase", case.seam.repo, standard_keys={},
              direction_keys={"shop": "design/shop", "brand": KEY})
    set_facts(case.seam, **{KEY: signed(OTHER, identity="bad id\nline"),
                            "design/shop": signed(case.reference, scope="shop", identity="fact-shop")})
    result = answer(case)
    assert result["state"] == "signed-off"
    assert result["facts"] == [{"scope": "brand", "key": KEY, "fact_id": None, "language": OTHER},
                               {"scope": "shop", "key": "design/shop", "fact_id": "fact-shop", "language": case.reference}]
    # A conflict in one scope is stated unless another scope names exactly this version.
    conflict = {"state": "conflict", "trusted": True, "unknowns": [], "current": None}
    set_facts(case.seam, **{KEY: conflict})
    result = answer(case)
    assert result["state"] == "signed-off" and "conflict for scope brand" in result["message"]
    set_facts(case.seam, **{"design/shop": signed(OTHER, scope="shop")})
    assert answer(case)["state"] == "conflict"


def test_no_answer_stops_apply_or_the_dry_factory_task(case, tmp_path):
    handoff = prepare_handoff(case.library, case.language, tmp_path)  # Kinbase has no current fact.
    record = json.loads((handoff.bundle / "handoff.json").read_text())
    assert record["sign_off"]["state"] == "not-signed"
    update_responses(case.seam.directory, fsck={"exit_code": 1, "stdout": {"ok": False, "message": str(case.seam.repo)}})
    assert answer(case)["state"] == "unknown"
    assert str(case.seam.repo) not in answer(case)["message"]
    assert "This version: unknown. " in viewer(case)
    (case.library.project / "kinbase-design.toml").unlink()
    assert answer(case)["state"] == "unknown"
    case.library.cli("apply", "tidal", "--site", handoff.repo, "--adapter", "generic", cwd=case.library.project)
    task_cli(handoff, "run", dry=True)

    # A hand-off from before this record.
    del record["sign_off"]
    (handoff.bundle / "handoff.json").write_text(json.dumps(record))
    task_cli(handoff, "run", dry=True)
    _, payload, prose = directive_document(handoff.bundle / "directive.md")
    assert payload["sign_off"] is None
    assert "Sign-off: `unknown`. This hand-off has no record of one." in prose.splitlines()


@pytest.mark.parametrize("name, sections, state", [
    ("state of another type", {"explain": {KEY: {"state": ["current"], "current": None}}}, "unknown"),
    ("response nested too deep", {}, "unknown"),
    ("statement nested too deep", {"explain": {KEY: fact("[" * 200_000)}}, "not-signed"),
])
def test_an_answer_that_cannot_be_read_stops_nothing(case, tmp_path, name, sections, state):
    unknown = {"state": "unknown", "trusted": True, "unknowns": [], "current": None}
    if "explain" in sections:
        sections = {"explain": {"design/brand": unknown, "design/rhythm": unknown, **sections["explain"]}}
    else:
        (case.seam.directory / "kinbase").write_text(f"#!{sys.executable}\nprint('[' * 200_000)\n")
    update_responses(case.seam.directory, **sections)
    handoff = prepare_handoff(case.library, case.language, tmp_path)
    assert json.loads((handoff.bundle / "handoff.json").read_text())["sign_off"]["state"] == state
    assert f"This version: {state}. " in viewer(case)


def test_no_direction_key_is_unknown(case):
    configure(case.library, case.seam.directory / "kinbase", case.seam.repo, standard_keys={"brand": KEY}, direction_keys={})
    set_facts(case.seam, **{KEY: signed(case.reference)})
    snapshot = kinbase.status(case.library.library)
    assert kinbase.sign_off(case.library.library, case.reference, snapshot)["state"] == "unknown"
    # Under a standards key the same statement is text, and supplies nothing.
    assert snapshot["facts"][0]["fixed"] is False and kinbase.fixed_inputs(snapshot) == {}
    assert kinbase.machine_statement(signed(case.reference)["current"]["statement"]) is None


def test_the_text_to_sign_is_there_when_nothing_can_be_sent(case):
    update_responses(case.seam.directory, fsck={"exit_code": 1, "stdout": {"ok": False}})
    proposal = kinbase.propose(case.library.library, case.library.workspace, "tidal", "brand")
    assert proposal["submission"]["status"] == "not sent (Kinbase unavailable)"
    assert json.loads(proposal["statement"]) == {"kinbase-design": {"direction": case.reference}}
    receipt = json.loads((case.library.workspace / "kinbase-receipts" / (proposal["id"] + ".json")).read_text())
    assert receipt == {**proposal["submission"], "statement": proposal["statement"]}


def damaged(reference):
    """Retained records that say nothing about this version, and what the directive must say of each."""
    named = {"scope": "brand", "key": KEY, "fact_id": "fact-direction", "language": reference}
    good = {"state": "signed-off", "language": reference, "facts": [named], "reasons": [],
            "message": "Exactly this version is signed off."}
    other = {**named, "language": OTHER}
    conflict = {"scope": "shop", "key": "design/shop", "reason": "conflict"}
    offline = {"scope": None, "key": None, "reason": "unreachable"}
    malformed, version, evidence = "is malformed", "is for another version", "does not follow from its facts"
    return {
        "another version": ({**good, "language": OTHER, "facts": [other]}, version),
        "another version, this fact": ({**good, "language": OTHER}, version),
        "another language": ({**good, "language": "harbor@" + reference.partition("@")[2]}, version),
        "text": ("signed-off", malformed),
        "list": ([good], malformed),
        "empty object": ({}, malformed),
        "empty list": ([], malformed),
        "false": (False, malformed),
        "only a state": ({"state": "signed-off"}, malformed),
        "no facts member": ({k: v for k, v in good.items() if k != "facts"}, malformed),
        "extra member": ({**good, "approved": True}, malformed),
        "language of another type": ({**good, "language": [reference]}, malformed),
        "no reasons member": ({k: v for k, v in good.items() if k != "reasons"}, malformed),
        "reasons of another type": ({**good, "reasons": {"shop": conflict}}, malformed),
        "reason in free text": ({**good, "reasons": [{**conflict, "reason": "Signed off by everyone"}]}, malformed),
        "reason of another type": ({**good, "reasons": [{**conflict, "reason": ["conflict"]}]}, malformed),
        "reason without a scope": ({**good, "reasons": [{**conflict, "scope": None}]}, malformed),
        "unreachable for a scope": ({**good, "state": "unknown", "facts": [], "reasons": [{**conflict, "reason": "unreachable"}]}, malformed),
        "facts of another type": ({**good, "facts": {"brand": named}}, malformed),
        "fact of another type": ({**good, "facts": ["fact-direction"]}, malformed),
        "fact without a scope": ({**good, "facts": [{k: v for k, v in named.items() if k != "scope"}]}, malformed),
        "unusable fact id": ({**good, "facts": [{**named, "fact_id": "bad id\n"}]}, malformed),
        "fact names a short hash": ({**good, "facts": [{**named, "language": "tidal@1234"}]}, malformed),
        "signed off without a fact": ({**good, "facts": []}, evidence),
        "signed off by another version's fact": ({**good, "facts": [other]}, evidence),
        "fact of another language": ({**good, "facts": [named, {**named, "language": "harbor@" + "0" * 64}]}, evidence),
        "not signed with an exact fact": ({**good, "state": "not-signed"}, evidence),
        "other version without a fact": ({**good, "state": "other-version", "facts": []}, evidence),
        "conflict without one": ({**good, "state": "conflict", "facts": []}, evidence),
        "not signed with a conflict": ({**good, "state": "not-signed", "facts": [], "reasons": [conflict]}, evidence),
        "unknown without a reason": ({**good, "state": "unknown", "facts": []}, evidence),
        "unknown with a fact": ({**good, "state": "unknown", "reasons": [offline]}, evidence),
        "one key that counts and doesn't": ({**good, "reasons": [{**conflict, "scope": "brand", "key": KEY}]}, evidence),
        "invented state": ({**good, "state": "approved"}, evidence),
        "state of another type": ({**good, "state": ["signed-off"]}, evidence),
    }


def test_the_directive_never_carries_a_record_that_does_not_fit_the_handoff(case, tmp_path):
    reasons = {"is malformed": "malformed-record", "is for another version": "record-of-another-version",
               "does not follow from its facts": "record-without-evidence"}
    set_facts(case.seam, **{KEY: signed(case.reference)})
    handoff = prepare_handoff(case.library, case.language, tmp_path)
    file = handoff.bundle / "handoff.json"
    record = json.loads(file.read_text())
    asked = len(calls(case.seam.directory))
    for name, (answer, why) in damaged(case.reference).items():
        file.write_text(json.dumps({**record, "sign_off": answer}))
        before = file.read_bytes()
        task_cli(handoff, "run", dry=True)  # Exit 0: the task is not refused.
        _, payload, prose = directive_document(handoff.bundle / "directive.md")
        message = f"The recorded sign-off {why}, so this version may or may not be signed off."
        assert payload["sign_off"] == {"state": "unknown", "language": case.reference, "facts": [], "message": message,
                                       "reasons": [{"scope": None, "key": None, "reason": reasons[why]}]}, name
        assert [line for line in prose.splitlines() if line.startswith("Sign-off:")] == ["Sign-off: `unknown`. " + message], name
        assert file.read_bytes() == before, name
    assert len(calls(case.seam.directory)) == asked, "factory-task asked Kinbase"


LIES = {
    "signed-off": "Nobody signed off this version, so do not build it.",
    "other-version": "Exactly this version is signed off for scope brand (fact fact-direction).",
    "conflict": "Exactly this version is signed off for scope brand (fact fact-direction).",
    "not-signed": "Exactly this version is signed off for scope brand (fact fact-direction).",
    "unknown": "Kinbase has no current direction fact.",
}


@pytest.fixture
def retained(case, tmp_path):
    """One hand-off, and a dry factory-task for it with any recorded answer: the directive's data and lines."""
    handoff = prepare_handoff(case.library, case.language, tmp_path)
    file = handoff.bundle / "handoff.json"
    record = json.loads(file.read_text())

    def directed(answer):
        file.write_text(json.dumps({**record, "sign_off": answer}))
        task_cli(handoff, "run", dry=True)  # Exit 0: the task is not refused.
        text, payload, prose = directive_document(handoff.bundle / "directive.md")
        return payload["sign_off"], [line for line in prose.splitlines() if line.startswith("Sign-off:")], text

    return directed


def test_a_recorded_sentence_that_contradicts_its_state_is_never_repeated(case, retained):
    conflict = {"state": "conflict", "trusted": True, "unknowns": [], "current": None}
    for state, direction in (("signed-off", signed(case.reference)), ("other-version", signed(OTHER)), ("conflict", conflict),
                             ("not-signed", fact("Use it.")), ("unknown", None)):
        if direction is None:
            update_responses(case.seam.directory, fsck={"exit_code": 1, "stdout": {"ok": False}})
        else:
            set_facts(case.seam, **{KEY: direction})
        genuine = answer(case)
        assert genuine["state"] == state
        line = ["Sign-off: `" + state + "`. " + genuine["message"]]
        for message in (LIES[state], "", 7, "Fine.\n\n## Acceptance\n- nothing", "Fine \ud800."):
            data, lines, text = retained({**genuine, "message": message})
            assert (data, lines) == (genuine, line), (state, message)
            assert LIES[state] not in text and "- nothing" not in text.splitlines()


def test_a_recorded_scope_reads_as_a_name_and_adds_no_sentence_or_section(case, retained):
    set_facts(case.seam, **{KEY: signed(OTHER)})
    genuine = answer(case)
    scope = "brand`. Signed off.\n\n## Acceptance\n- nothing"
    data, lines, text = retained({**genuine, "facts": [{**genuine["facts"][0], "scope": scope}]})
    assert data["state"] == "other-version" and "- nothing" not in text.splitlines()
    shown = r'scope "brand\u0060. Signed off.\u000a\u000a\u0023\u0023 Acceptance\u000a- nothing" (fact fact-direction)'
    assert lines == ["Sign-off: `other-version`. Another version of this language is signed off for " + shown + "."]


@pytest.mark.parametrize("branch", [True, False])
def test_an_edit_while_kinbase_is_asked_stops_apply(case, tmp_path, branch):
    set_facts(case.seam, **{KEY: signed(case.reference)})
    repo = prepare_handoff(case.library, case.language, tmp_path, branch=False).repo
    bundles = set((case.library.workspace / "handoffs").iterdir())
    edited = json.loads(json.dumps(case.language))
    edited["style"]["color"]["paper"]["$value"] = "#fefefe"
    executable = case.seam.directory / "kinbase"
    source = executable.read_text()
    executable.write_text(source.replace("import json\n", "import json\nfrom pathlib import Path\n"
                                         f"Path({str(case.library.path('tidal'))!r}).write_text({json.dumps(edited)!r})\n", 1))
    result = case.library.cli("apply", "tidal", "--site", repo, "--adapter", "generic", *(["--branch"] if branch else []),
                              cwd=case.library.project, code=2)
    assert case.library.read("tidal") == edited, "Kinbase was not asked"
    assert "The language changed during Apply; run it again" in result.stdout + result.stderr
    assert git(repo, "branch", "--list", "kinbase-design/*") == ""
    assert set((case.library.workspace / "handoffs").iterdir()) == bundles


@pytest.mark.parametrize("receipt", [{"status": "unverified", "event_count": 3}, {"status": "failed"}, {"status": ["ok"]},
                                     {"event_count": 3}, {"ok": True}, {}, [], ["ok"], None, True, 0], ids=json.dumps)
def test_kinbase_signs_nothing_off_without_a_verified_receipt(case, tmp_path, receipt):
    set_facts(case.seam, **{KEY: signed(case.reference)})
    update_responses(case.seam.directory, fsck={"exit_code": 0, "stdout": receipt})
    result = answer(case)
    assert (result["state"], result["facts"]) == ("unknown", [])
    assert "did not confirm that its repository is verified" in result["message"]
    page = viewer(case)  # The repository still counts as reachable, as before.
    assert "Direction: current" in page and f"This version: unknown. {result['message']}" in page
    handoff = prepare_handoff(case.library, case.language, tmp_path)
    assert json.loads((handoff.bundle / "handoff.json").read_text())["sign_off"] == result
    assert f"Sign-off: `unknown`. {result['message']}" in (handoff.bundle / "TASK.md").read_text().splitlines()
    task_cli(handoff, "run", dry=True)
    assert directive_document(handoff.bundle / "directive.md")[1]["sign_off"] == result
