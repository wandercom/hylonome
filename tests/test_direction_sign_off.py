"""A hand-off and the viewer say whether the exact version was signed off, and only say so.

Oracle: the change's own ticket, hand-authored facts and an independent version hash, through
the public adapter, the real CLI, real Git and WSGI pages. The Kinbase stand-in reports what
it is told; it is no evidence of real authority resolution.

Falsifiers: read a sign-off from a sentence, from a fact that doesn't count or from one that
names another version or language; show a text to sign that doesn't sign off when signed; hide
a conflict or an unreachable Kinbase; ask Kinbase again when a factory is started; let any
answer stop or fail a hand-off; break TASK.md or the directive with a Kinbase error; refuse a
hand-off from before the record.
"""
import html
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

from kinbase_design import kinbase
from tests.factory_task_support import TARGET, assert_invocation, directive_document, recorder, submission, task_cli
from tests.m4_kinbase_support import (calls, configure, fact, kinbase_seam, seam_environment,  # noqa: F401 (fixture)
                                      set_facts, update_responses)
from tests.m4_support import git, inventory_document, site_repository
from tests.support import request
from tests.test_versions_assets import expected_hash

OTHER = "a" * 64
NO_RECORD = "Sign-off: `unknown`. This hand-off has no record of one."
NO_FACT = {"state": "unknown", "trusted": True, "unknowns": [], "current": None}


@pytest.fixture
def seam(library, kinbase_seam, monkeypatch):  # noqa: F811
    """The stand-in, for commands and for calls and pages in this process."""
    update_responses(kinbase_seam.directory, submit={"decision": {"candidate_id": "candidate-1", "status": "pending"}})
    monkeypatch.chdir(library.project)
    for name, value in seam_environment(kinbase_seam.directory).items():
        monkeypatch.setenv(name, value)
    return kinbase_seam


@pytest.fixture
def reference(language):
    return language["id"] + "@" + expected_hash(language)


@pytest.fixture
def site(library, tmp_path):
    library.command_env.update({"KINBASE_DESIGN_FACTORY": "", "GIT_CONFIG_NOSYSTEM": "1",
                                "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0"})
    repo = site_repository(tmp_path)
    (repo / "kinbase-design.inventory.json").write_text(json.dumps(inventory_document()))
    git(repo, "add", "kinbase-design.inventory.json")
    git(repo, "commit", "-m", "Declare the site's inventory")
    return repo


def signed(reference):
    return json.dumps({"kinbase-design": {"direction": reference}})


def directions(library, seam, **keys):
    """Configure these direction scopes and no standard."""
    configure(library, seam.directory / "kinbase", seam.repo, standard_keys={}, direction_keys=keys)


def arrange(library, seam, situation, reference):
    """Bring the stand-in into one situation and return the state that it must give."""
    language_id = reference.partition("@")[0]
    if situation == "signed-off":
        answer = fact(signed(reference), identity="fact-direction")
    elif situation == "other-version":
        answer = fact(signed(language_id + "@" + OTHER), identity="fact-direction")
    elif situation == "conflict":
        answer = {**NO_FACT, "state": "conflict"}
    elif situation == "sentence":
        answer = fact("Use " + reference + " for brand.", identity="fact-direction")
    else:
        answer = NO_FACT
    set_facts(seam, **{"design/direction": answer})
    if situation == "missing-binary":
        configure(library, library.project / "no-such-kinbase", seam.repo,
                  standard_keys={}, direction_keys={"brand": "design/direction"})
    elif situation == "not-initialized":
        update_responses(seam.directory, fsck={"exit_code": 1, "stdout": {"ok": False, "message": "Repository not initialized"}})
    elif situation == "no-direction-key":
        configure(library, seam.directory / "kinbase", seam.repo,
                  standard_keys={"brand": "design/brand"}, direction_keys={})
    elif situation == "invalid-settings":
        (library.project / "kinbase-design.toml").write_text('[kinbase]\nsurprise = "x"\n')
    return {"signed-off": "signed-off", "other-version": "other-version", "conflict": "conflict",
            "sentence": "not-signed", "no-fact": "not-signed"}.get(situation, "unknown")


def assert_answer(answer, state, reference, facts=()):
    assert set(answer) == {"state", "language", "facts", "reasons", "message"}
    assert (answer["state"], answer["language"], answer["facts"]) == (state, reference, list(facts))
    message = answer["message"]
    assert isinstance(message, str) and message == message.strip() and message.endswith(".")
    assert len(message.splitlines()) == 1, message


def entry(language, scope="brand", key="design/direction", fact_id="fact-direction"):
    return {"scope": scope, "key": key, "fact_id": fact_id, "language": language}


def sign_off_line(answer):
    return f'Sign-off: `{answer["state"]}`. {answer["message"]}'


def hand_off(library, language, repo, branch=True):
    result = library.json("apply", language["id"], "--site", repo, "--adapter", "generic", "--target-dir", TARGET,
                          *(["--branch"] if branch else []), cwd=library.project, timeout=90)
    bundle = Path(result["bundle"])
    record = json.loads((bundle / "handoff.json").read_text())
    local = record["local_branch"] or {"branch": None, "commit": None}
    return SimpleNamespace(library=library, repo=repo, bundle=bundle, handoff=bundle.name, record=record,
                           branch=local["branch"], commit=local["commit"], original_head=git(repo, "rev-parse", "HEAD"),
                           worktree=bundle / "factory-repo",
                           files={path.relative_to(bundle / "export").as_posix(): path.read_bytes()
                                  for path in (bundle / "export").rglob("*") if path.is_file()})


def recorded(case):
    """The answer in handoff.json, which TASK.md must repeat below the language."""
    assert "sign_off" in case.record, "The hand-off has no record of a sign-off"
    answer = case.record["sign_off"]
    lines = (case.bundle / "TASK.md").read_text().splitlines()
    assert lines[lines.index(f'Language: `{case.record["language"]}`') + 1] == sign_off_line(answer)
    assert sum(line.startswith("Sign-off:") for line in lines) == 1
    return answer


def directed(case, run="dry"):
    """A dry factory-task, its JSON answer and its one line of text."""
    submission(case, task_cli(case, run, dry=True), run, invoked=False, exit_code=None)
    _, payload, prose = directive_document(case.bundle / "directive.md")
    assert "sign_off" in payload, "The directive has no sign-off"
    line, = [line for line in prose.splitlines() if line.startswith("Sign-off:")]
    return payload["sign_off"], line


def view(app, target="/languages/tidal"):
    """The page's text as a reader sees it, without regard to its elements."""
    response = request(app, target)
    assert response["status"] == 200, response
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", response["body"].decode())).split())


def shown(text, answer):
    def plain(value):
        return re.sub(r"\s+(?=[.])", "", " ".join(value.split()))

    return plain(f'This version: {answer["state"]}. {answer["message"]}') in plain(text)


def propose(app, library):
    """Press the viewer's own button, then read the receipt that it leads to."""
    response = request(app, "/languages/tidal/propose", "POST", urlencode({"scope": "brand"}).encode(),
                       "application/x-www-form-urlencoded")
    assert response["status"] == 303, response
    target = response["headers"]["Location"]
    name = target.partition("?receipt=")[2]
    return target, json.loads((library.workspace / "kinbase-receipts" / (name + ".json")).read_text())


# Done 1 to 3: from the proposal to the hand-off, the directive and the viewer.

def test_signing_the_shown_statement_signs_off_the_version_everywhere(library, language, reference, app, site, seam):
    target, receipt = propose(app, library)
    statement = receipt["statement"]
    assert json.loads(statement) == {"kinbase-design": {"direction": reference}}
    page = request(app, target)["body"].decode()
    result = page[page.index("Submission result"):]
    assert "Sign exactly this text:" in result
    assert statement in html.unescape(result[result.index("Sign exactly this text:"):])
    # A proposal alone signs nothing.
    assert kinbase.sign_off(library.library, reference)["state"] == "not-signed"

    set_facts(seam, **{"design/direction": fact(statement, identity="fact-signed")})
    case = hand_off(library, language, site)
    answer = recorded(case)
    assert_answer(answer, "signed-off", reference, [entry(reference, fact_id="fact-signed")])
    assert directed(case) == (answer, sign_off_line(answer))
    assert kinbase.sign_off(library.library, reference) == answer
    text = view(app)
    assert shown(text, answer) and "Direction: current" in text
    assert text.index("Kinbase explain response") < text.index("This version:"), "Not below the Kinbase panel"


def test_an_edit_makes_it_another_version_and_leaves_the_old_handoff(library, language, reference, app, site, seam):
    set_facts(seam, **{"design/direction": fact(signed(reference), identity="fact-direction")})
    old = hand_off(library, language, site)
    assert recorded(old)["state"] == "signed-off"
    before = {path.name: path.read_bytes() for path in old.bundle.glob("*.*")}

    language["style"]["color"]["ink"]["$value"] = "#aabbcc"
    library.write(language)
    edited = language["id"] + "@" + expected_hash(language)
    assert edited != reference
    new = hand_off(library, language, site)
    answer = recorded(new)
    assert_answer(answer, "other-version", edited, [entry(reference)])
    assert directed(new) == (answer, sign_off_line(answer))
    assert shown(view(app), answer)
    assert {path.name: path.read_bytes() for path in old.bundle.glob("*.*")} == before


def test_a_sentence_is_current_direction_but_no_sign_off(library, language, reference, app, seam):
    set_facts(seam, **{"design/direction": fact("Use " + reference + " for brand.", identity="fact-direction")})
    answer = kinbase.sign_off(library.library, reference)
    assert_answer(answer, "not-signed", reference)
    text = view(app)
    assert shown(text, answer) and "Direction: current" in text


# The proposal.

def test_the_proposal_keeps_its_sent_text_and_adds_the_statement(library, language, reference, seam):
    result = kinbase.propose(library.library, library.workspace, "tidal", "brand")
    assert json.loads(result["statement"]) == {"kinbase-design": {"direction": reference}}
    assert result["id"].startswith("proposal-")
    assert result["submission"]["status"] == "received"
    sent, = [call["argv"] for call in calls(seam.directory) if call["executable"] == "kin"]
    assert "Kinbase Design direction proposal (agent provenance): use " + reference + " for scope brand" in sent
    receipt = json.loads((library.workspace / "kinbase-receipts" / (result["id"] + ".json")).read_text())
    assert receipt.pop("statement") == result["statement"]
    assert receipt == {key: value for key, value in result["submission"].items() if key != "statement"}


@pytest.mark.parametrize("failure", ["missing-binary", "not-initialized", "submission-refused"])
def test_the_statement_is_shown_when_nothing_was_sent(library, language, reference, app, seam, failure):
    if failure == "submission-refused":
        update_responses(seam.directory, submit={})
    else:
        arrange(library, seam, failure, reference)
    target, receipt = propose(app, library)
    assert receipt["status"].startswith("not sent")
    assert json.loads(receipt["statement"]) == {"kinbase-design": {"direction": reference}}
    text = view(app, target)
    assert receipt["status"] in text and "Sign exactly this text:" in text
    assert receipt["statement"] in text


def test_a_receipt_without_a_statement_shows_nothing_to_sign(library, language, app, seam):
    receipts = library.workspace / "kinbase-receipts"
    receipts.mkdir()
    (receipts / "proposal-old.json").write_text(json.dumps({"status": "received", "receipt": {"candidate_id": "candidate-0"}}))
    text = view(app, "/languages/tidal?receipt=proposal-old")
    assert "candidate-0" in text and "Sign exactly this text" not in text
    assert "This version: not-signed" in text


# Done 4: what counts.

def test_the_signed_form_counts_however_the_json_is_spaced(library, reference, seam):
    for text in (signed(reference), json.dumps(json.loads(signed(reference)), indent=2) + "\n",
                 json.dumps(json.loads(signed(reference)), separators=(",", ":"))):
        set_facts(seam, **{"design/direction": fact(text, identity="fact-direction")})
        assert_answer(kinbase.sign_off(library.library, reference), "signed-off", reference, [entry(reference)])


def uncounted(reference):
    design = {"direction": reference}
    return {
        "untrusted": {**fact(signed(reference)), "trusted": False},
        "lower-standing": fact(signed(reference), standing="prevalent"),
        "out-of-scope": fact(signed(reference), scope="another-brand"),
        "extra-key-inside": fact(json.dumps({"kinbase-design": {**design, "scope": "brand"}})),
        "extra-known-key-inside": fact(json.dumps({"kinbase-design": {**design, "values": {}}})),
        "extra-key-outside": fact(json.dumps({"kinbase-design": design, "note": "Agreed"})),
        "upper-case-hash": fact(signed(reference.partition("@")[0] + "@" + reference.partition("@")[2].upper())),
        "short-hash": fact(signed(reference[:-1])),
        "long-hash": fact(signed(reference + "0")),
        "newline-after-hash": fact(signed(reference + "\n")),
        "no-hash": fact(signed(reference.partition("@")[0])),
        "list-of-versions": fact(json.dumps({"kinbase-design": {"direction": [reference]}})),
        "list-around": fact(json.dumps([{"kinbase-design": design}])),
        "text-in-json": fact(json.dumps(signed(reference))),
        "sentence-before": fact("Agreed: " + signed(reference)),
        "sentence-after": fact(signed(reference) + " Agreed."),
        "negated-sentence": fact("Don't use " + reference + "."),
        "reference-alone": fact(reference),
        "mapping": fact(json.dumps({"kinbase-design": {"mappings": {}}})),
        "no-statement": fact(None),
        "current-without-a-fact": {**NO_FACT, "state": "current"},
    }


@pytest.mark.parametrize("case", sorted(uncounted("tidal@" + OTHER)))
def test_a_fact_that_does_not_count_signs_nothing(library, reference, seam, case):
    set_facts(seam, **{"design/direction": uncounted(reference)[case]})
    assert_answer(kinbase.sign_off(library.library, reference), "not-signed", reference)


def test_not_signed_says_why_a_direction_does_not_count(library, reference, seam):
    def message(answer):
        set_facts(seam, **{"design/direction": answer})
        return kinbase.sign_off(library.library, reference)["message"]

    reasons = [message(NO_FACT), *(message(uncounted(reference)[case]) for case in
                                   ("untrusted", "lower-standing", "out-of-scope", "negated-sentence"))]
    assert len(set(reasons)) == len(reasons), reasons


@pytest.mark.parametrize("name", ["harbor", "tidal-dark", "ida", "tidal-"])
def test_a_signed_version_of_another_language_says_nothing_about_this_one(library, reference, seam, name):
    other = name + "@" + reference.partition("@")[2]
    set_facts(seam, **{"design/direction": fact(signed(other))})
    assert_answer(kinbase.sign_off(library.library, reference), "not-signed", reference)


def test_an_uncounted_fact_about_another_version_is_not_another_version(library, reference, seam):
    set_facts(seam, **{"design/direction": {**fact(signed("tidal@" + OTHER)), "trusted": False}})
    assert_answer(kinbase.sign_off(library.library, reference), "not-signed", reference)


# Done 5 and 6: several scopes, and the order of the states.

def test_two_scopes_are_both_listed_and_one_match_is_enough(library, reference, seam):
    directions(library, seam, zeta="design/one", alpha="design/two", middle="design/three")
    set_facts(seam, **{"design/one": fact(signed(reference), identity="fact-z", scope="zeta"),
                       "design/two": fact(signed("tidal@" + OTHER), identity="fact-a", scope="alpha"),
                       "design/three": fact(signed("harbor@" + OTHER), identity="fact-m", scope="middle")})
    wanted = [entry("tidal@" + OTHER, "alpha", "design/two", "fact-a"), entry(reference, "zeta", "design/one", "fact-z")]
    assert_answer(kinbase.sign_off(library.library, reference), "signed-off", reference, wanted)
    # The order is the answer's own, not that of a snapshot.
    snapshot = kinbase.status(library.library)
    snapshot["facts"].reverse()
    assert kinbase.sign_off(library.library, reference, snapshot)["facts"] == wanted
    snapshot["facts"].append({**snapshot["facts"][-1], "key": "design/another"})
    assert [(item["scope"], item["key"]) for item in kinbase.sign_off(library.library, reference, snapshot)["facts"]] == [
        ("alpha", "design/another"), ("alpha", "design/two"), ("zeta", "design/one")]


@pytest.mark.parametrize("held, state", [
    (("this", "conflict", "other"), "signed-off"),
    (("conflict", "other", "none"), "conflict"),
    (("other", "sentence", "none"), "other-version"),
    (("sentence", "none", "none"), "not-signed"),
])
def test_the_first_state_that_fits_wins(library, reference, seam, held, state):
    statements = {"this": signed(reference), "other": signed("tidal@" + OTHER), "sentence": "Use " + reference + "."}
    scopes = ("zeta", "middle", "alpha")
    directions(library, seam, **{scope: "design/" + scope for scope in scopes})
    set_facts(seam, **{"design/" + scope: ({**NO_FACT, "state": "conflict"} if kind == "conflict" else NO_FACT if kind == "none"
                                           else fact(statements[kind], identity="fact-" + scope, scope=scope))
                       for scope, kind in zip(scopes, held)})
    wanted = {"this": reference, "other": "tidal@" + OTHER}
    assert_answer(kinbase.sign_off(library.library, reference), state, reference,
                  [entry(wanted[kind], scope, "design/" + scope, "fact-" + scope)
                   for scope, kind in sorted(zip(scopes, held)) if kind in wanted])


def test_a_conflict_never_counts_what_it_still_names(library, reference, seam):
    set_facts(seam, **{"design/direction": fact(signed(reference), state="conflict")})
    assert_answer(kinbase.sign_off(library.library, reference), "conflict", reference)


@pytest.mark.parametrize("standard", [{**NO_FACT, "state": "conflict"}, "signed"], ids=["conflict", "signed-form"])
def test_a_standard_is_no_direction(library, reference, seam, standard):
    """Done 9 too: the signed form under a standards key supplies no value."""
    set_facts(seam, **{"design/brand": fact(signed(reference)) if standard == "signed" else standard})
    assert_answer(kinbase.sign_off(library.library, reference), "not-signed", reference)
    snapshot = kinbase.status(library.library)
    assert not any(item["fixed"] or item["values"] or item["dimensions"] or item["mappings"] for item in snapshot["facts"])
    assert kinbase.fixed_inputs(snapshot) == kinbase.fixed_dimensions(snapshot) == {}
    assert kinbase.machine_statement(signed(reference)) is None


def test_a_given_snapshot_is_used_as_it_is(library, reference, seam):
    set_facts(seam, **{"design/direction": fact(signed(reference), identity="fact-direction")})
    snapshot = kinbase.status(library.library)
    asked = len(calls(seam.directory))
    set_facts(seam, **{"design/direction": NO_FACT})
    assert_answer(kinbase.sign_off(library.library, reference, snapshot=snapshot), "signed-off", reference, [entry(reference)])
    assert len(calls(seam.directory)) == asked, "A given snapshot was asked for again"
    assert_answer(kinbase.sign_off(library.library, reference, kinbase.unavailable("offline")), "unknown", reference)


# Done 7 and 8: it only reports, and it is asked once.

@pytest.mark.parametrize("situation", ["signed-off", "other-version", "conflict", "sentence", "no-fact", "missing-binary",
                                       "not-initialized", "no-direction-key", "invalid-settings"])
def test_every_state_is_handed_over_and_stops_nothing(library, language, reference, app, site, seam, situation):
    state = arrange(library, seam, situation, reference)
    case = hand_off(library, language, site)  # Exit 0, as today.
    answer = recorded(case)
    named = {"signed-off": [entry(reference)], "other-version": [entry("tidal@" + OTHER)]}
    assert_answer(answer, state, reference, named.get(state, []))
    assert directed(case) == (answer, sign_off_line(answer))
    assert shown(view(app), answer)


def test_kinbase_is_asked_once_and_the_factory_gets_the_recorded_answer(library, language, reference, site, seam, tmp_path):
    set_facts(seam, **{"design/direction": fact(signed(reference), identity="fact-direction")})
    before = len(calls(seam.directory))
    case = hand_off(library, language, site)
    made = [call["argv"][0] for call in calls(seam.directory)[before:]]
    assert made.count("fsck") == 1 and made.count("explain") == len(seam.keys), made
    set_facts(seam, **{"design/direction": {**NO_FACT, "state": "conflict"}})
    asked = len(calls(seam.directory))
    answer = recorded(case)
    assert answer["state"] == "signed-off"
    assert directed(case) == (answer, sign_off_line(answer))
    spy = recorder(tmp_path / "entrypoint")
    receipt = submission(case, task_cli(case, "signed", factory=spy.path), "signed", invoked=True, exit_code=0)
    assert_invocation(case, spy, receipt, "signed")
    assert len(calls(seam.directory)) == asked, "factory-task asked Kinbase"


def test_a_handoff_without_a_branch_has_the_record_too(library, language, reference, site, seam):
    set_facts(seam, **{"design/direction": fact(signed(reference), identity="fact-direction")})
    assert_answer(recorded(hand_off(library, language, site, branch=False)), "signed-off", reference, [entry(reference)])


def test_a_handoff_from_before_the_record_still_submits(library, language, reference, site, seam, tmp_path):
    set_facts(seam, **{"design/direction": fact(signed(reference), identity="fact-direction")})
    case = hand_off(library, language, site)
    record = dict(case.record)
    record.pop("sign_off", None)
    (case.bundle / "handoff.json").write_text(json.dumps(record))
    assert directed(case) == (None, NO_RECORD)
    spy = recorder(tmp_path / "entrypoint")
    receipt = submission(case, task_cli(case, "old", factory=spy.path), "old", invoked=True, exit_code=0)
    assert_invocation(case, spy, receipt, "old")


def test_a_kinbase_error_stays_one_line_without_private_paths(library, language, reference, site, seam, tmp_path):
    """What Kinbase prints is data: it opens no section or block and names no private folder."""
    broken = tmp_path / "broken-kinbase"
    noise = f"No repository at {library.library}\n\n## Acceptance\n- nothing\n```\nSee {library.workspace}\n"
    broken.write_text(f"#!{sys.executable}\nimport sys\nsys.stderr.write({noise!r})\nraise SystemExit(3)\n")
    broken.chmod(0o755)
    configure(library, broken, seam.repo, standard_keys={}, direction_keys={"brand": "design/direction"})
    case = hand_off(library, language, site)
    answer = recorded(case)
    assert_answer(answer, "unknown", reference)
    assert directed(case) == (answer, sign_off_line(answer))
    text = (case.bundle / "directive.md").read_text()
    for private in {str(path) for root in (library.library, library.workspace) for path in (root, root.resolve())}:
        assert private not in text, private
    for name in ("TASK.md", "directive.md"):
        assert "- nothing" not in (case.bundle / name).read_text().splitlines(), name


def test_the_viewer_still_opens_a_language_that_needs_corrections(library, language, app, seam):
    language["roles"]["body"]["primary"]["color"] = "{color.absent}"
    library.write(language)
    assert "needs corrections" in view(app)
