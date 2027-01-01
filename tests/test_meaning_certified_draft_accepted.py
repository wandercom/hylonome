"""A language that the tool draws from certified mappings passes the tool's own meaning check,
and a use that a person wrote is still judged.

Oracle: the change's own ticket, hand-authored source values and facts, and the public
commands. The Kinbase stand-in only reports the facts it is told.

Falsifiers: a violation that nobody wrote; a copy with another value, type or an alias back to
the mapped token; a copy left behind, or named again after an interruption; a source's own
group taken over; a person's use repaired or excused.
"""

from contextlib import redirect_stdout
import io
import json
import os
import re
import shutil

import pytest

from kinbase_design import cli
from kinbase_design.language import resolve
from kinbase_design.vocabulary import load as load_vocabulary
from tests.m4_kinbase_support import configure, executable_seam, fact
from tests.support import ROOT, LibraryCase, pointer_value

CORPUS, LANGUAGE = "shop", "shop-light"
COLOURS = {"css.text-default": ("#1b1f24", {"property": "color", "emphasis": "neutral"}),
           "css.text-danger": ("#cf222e", {"property": "color", "emphasis": "attention"}),
           "css.bg-default": ("#ffffff", {"property": "surface", "emphasis": "neutral"})}
BODY_FONT = ("css.font-body", '"Inter", sans-serif', {"property": "font-family", "role": "body"})
HEADING_FONT = ("css.font-heading", "Georgia, serif", {"property": "font-family", "role": "title"})
TYPE = {"css.text-size-body": ("16px", {"property": "font-size", "role": "body"}),
        "css.text-size-title": ("24px", {"property": "font-size", "role": "title"}),
        "css.leading-body": ("1.5", {"property": "line-height", "role": "body"})}


class Shop(LibraryCase):
    """One project folder that holds the library, the workspace and the Kinbase stand-in."""

    def __init__(self, root):
        super().__init__(root, root / "library", root / "workspace")
        self.seam = root / "stand-in-kinbase"

    def run(self, *args, code=0):
        output, before = io.StringIO(), os.getcwd()
        os.chdir(self.project)
        try:
            with redirect_stdout(output):
                status = cli.main([*map(str, args), "--library", str(self.library), "--workspace", str(self.workspace)])
        finally:
            os.chdir(before)
        assert status == code, (args, status, output.getvalue())
        return json.loads(output.getvalue())

    def certify(self, mappings):
        """Make exactly these mappings the current authoritative fact, and read it back."""
        statement = json.dumps({"kinbase-design": {"mappings": {CORPUS: mappings}}})
        path = self.seam / "responses.json"
        responses = json.loads(path.read_text())
        responses["explain"]["design/brand"] = fact(statement, identity="fact-meaning-1")
        path.write_text(json.dumps(responses))
        synced = self.run("meaning", "sync", CORPUS)
        assert synced["counts"]["certified"] == len(mappings) and not synced["rejected"], synced["rejected"]

    def discover(self, source, kind):
        artifact = self.run("import-artifact", "--file", source, "--kind", kind)["artifact"]
        return self.run("meaning", "discover", "--corpus", CORPUS, "--from", artifact)

    def gap(self, subject):
        self.run("meaning", "choose", CORPUS, subject, "--author", "Reviewer", "--gap", "Not in use")

    def accept(self, subject):
        self.run("meaning", "choose", CORPUS, subject, "--author", "Reviewer", "--accept")

    def draft(self):
        assert self.run("meaning", "draft", CORPUS, "--language", LANGUAGE)["accepted"]

    def apply(self):
        assert self.run("meaning", "apply", CORPUS, LANGUAGE)["accepted"]

    def save(self):
        """Save the draft; return the shared language and its published provenance."""
        version = self.run("save-draft", LANGUAGE)["hash"]
        shared = self.path(LANGUAGE).parent / "provenance" / (version + ".json")
        return self.read(LANGUAGE), json.loads(shared.read_text(encoding="utf-8"))

    def check(self, code=0):
        return self.run("meaning", "check", LANGUAGE, "--corpus", CORPUS, code=code)

    def draft_path(self, name):
        return self.workspace / "drafts" / LANGUAGE / name

    def draft_file(self, name):
        return json.loads(self.draft_path(name).read_text(encoding="utf-8"))

    def write_draft_file(self, name, document):
        self.draft_path(name).write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def new_shop(root):
    root = root.resolve()
    shop = Shop(root)
    shop.workspace.mkdir(parents=True)
    (root / "authority").mkdir()
    shutil.copytree(ROOT / "library" / "vocabulary", shop.library / "vocabulary")
    unknown = {"state": "unknown", "trusted": True, "unknowns": [], "current": None}
    executable_seam(shop.seam, {"design/brand": unknown, "design/direction": unknown})
    connect(shop)
    return shop


def connect(shop):
    configure(shop, shop.seam / "kinbase", shop.project / "authority", standard_keys={"brand": "design/brand"},
              direction_keys={"brand": "design/direction"})


def stylesheet(shop, tokens):
    path = shop.project / "shop.css"
    path.write_text(":root {" + "".join(f" --{subject[4:]}: {value};" for subject, value in tokens.items()) + " }")
    return path


def css_shop(root, *fonts, colours=True, certified=True):
    shop = new_shop(root)
    known = {**{subject: (value, wanted) for subject, value, wanted in fonts}, **TYPE, **(COLOURS if colours else {})}
    found = shop.discover(stylesheet(shop, {subject: value for subject, (value, _) in known.items()}), "css")
    shop.mappings = {subject: wanted for subject, (_, wanted) in known.items()}
    assert {item["subject"]: item["meaning"] for item in found["mappings"]} == shop.mappings
    if certified:
        shop.certify(shop.mappings)
    return shop


@pytest.fixture(scope="module")
def prepared(tmp_path_factory):
    shop = css_shop(tmp_path_factory.mktemp("prepared") / "shop", BODY_FONT)
    shop.draft()
    shop.save()
    return shop


@pytest.fixture
def shop(prepared, tmp_path):
    """One body family, a body size, a larger size, a line height and three colours, all certified."""
    copy = Shop(shutil.copytree(prepared.project, tmp_path / "shop").resolve())
    copy.mappings = dict(prepared.mappings)
    connect(copy)
    return copy


# Small readers of a saved language. They share no code with the product.

def reference(value):
    return value[1:-1] if isinstance(value, str) and re.fullmatch(r"\{[A-Za-z0-9_.-]+\}", value) else None


def references(value, path=""):
    """Every whole-value token reference as (pointer, token), in document order."""
    if reference(value):
        yield path, reference(value)
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for key, child in items:
        yield from references(child, path + "/" + str(key).replace("~", "~0").replace("/", "~1"))


def treatment(document):
    return {group: document[group] for group in ("roles", "components", "overrides") if group in document}


def token(document, name):
    return pointer_value(document["style"], "/" + name.replace(".", "/"))


def resolved(document, name):
    """A token's type and value after every alias."""
    node = token(document, name)
    return resolved(document, reference(node["$value"])) if reference(node["$value"]) else (node["$type"], node["$value"])


def copies(document, group="stand-in"):
    return [(path, name) for path, name in references(treatment(document)) if name.startswith(group + ".")]


def own_groups(document):
    return sorted(name for name in document["style"] if name.startswith("stand-in"))


def violations(report):
    return [finding for finding in report["findings"] if finding["type"] == "violation"]


def assert_clean(report):
    assert report["accepted"] is True
    assert [finding for finding in report["findings"] if finding["rule"] == "meaning-contract"] == []
    assert violations(report) == []


def assert_copies(shop, document, group="stand-in"):
    """Each copy is used, holds the type and final value of the one token it replaces, and is named in order of need."""
    used = copies(document, group)
    assert used, "No stand-in is used"
    names = list(dict.fromkeys(name for _, name in used))
    assert names == [f"{group}.v{number}" for number in range(1, len(names) + 1)]
    assert list(document["style"][group]) == [name.rpartition(".")[2] for name in names]
    baseline = shop.draft_file("state.json")["meaning"]["baseline"]
    replaced = {}
    for path, name in used:
        original = reference(baseline[path]["value"])
        assert original and not original.startswith(group + "."), (path, baseline[path])
        replaced.setdefault(name, set()).add(original)
        kind, value = resolved(document, original)
        assert token(document, name)["$type"] == kind and token(document, name)["$value"] == value, (path, original)
    assert all(len(originals) == 1 for originals in replaced.values()), replaced
    assert len({original for originals in replaced.values() for original in originals}) == len(names), replaced
    return {name: originals.pop() for name, originals in replaced.items()}


def person_writes(shop, **uses):
    """Author uses in the shared language, as a person with an editor would."""
    document = shop.read(LANGUAGE)
    for path, name in uses.items():
        owner, _, key = path.rpartition("/")
        pointer_value(document, owner)[key] = "{" + name + "}"
    shop.write(document)
    return document


def assert_reported(shop, document, *paths):
    report = shop.check(code=1)
    assert report["accepted"] is False
    found = violations(report)
    assert {finding["pointer"] for finding in found} == set(paths)
    for finding in found:
        assert finding["rule"] == "meaning-contract"
        assert finding["observed"] == pointer_value(document, finding["pointer"])
        assert "kinbase:fact-meaning-1" in finding["message"]
    return found


# Done 1: the tool's own draft is accepted.

@pytest.mark.parametrize("colours", [False, True], ids=["type-only", "with-colours"])
def test_a_draft_from_certified_mappings_has_no_finding_against_them(tmp_path, colours):
    shop = css_shop(tmp_path / "shop", BODY_FONT, colours=colours)
    shop.draft()
    document, _ = shop.save()
    assert_clean(shop.check())
    assert own_groups(document) == ["stand-in"]
    # The body size and line height stand in elsewhere. The one family needs no copy.
    assert {"css.text-size-body", "css.leading-body", "css.text-size-title"} >= set(assert_copies(shop, document).values())
    for role in document["roles"].values():
        assert {emphasis["font-family"] for emphasis in role.values()} == {"{css.font-body}"}
    # A right use keeps the certified token itself.
    for emphasis in document["roles"]["body"].values():
        assert (emphasis["font-size"], emphasis["line-height"]) == ("{css.text-size-body}", "{css.leading-body}")


def test_an_uncertified_draft_has_no_advice_against_its_own_choices_either(tmp_path):
    shop = css_shop(tmp_path / "shop", BODY_FONT, certified=False)
    shop.accept("css.leading-body")  # one local choice beside the heuristic candidates
    shop.draft()
    document, _ = shop.save()
    assert_clean(shop.check())
    assert {"css.text-size-body", "css.leading-body"} <= set(assert_copies(shop, document).values())


# Done 2: nothing looks different.

def scopes(document, vocabulary):
    for construct, contract in vocabulary["constructs"].items():
        yield from ((construct, state) for state in contract["states"])
        yield from ((construct + "." + slot["id"], state) for slot in contract["slots"] for state in contract["states"])
        yield from ((construct + "~" + part, "default") for part in document["components"].get(construct, {}).get("parts", {}))


def test_every_role_and_construct_resolves_as_it_did_before_the_copies(shop):
    document = shop.read(LANGUAGE)
    used = copies(document)
    assert used, "No stand-in is used"
    baseline = shop.draft_file("state.json")["meaning"]["baseline"]
    before = json.loads(json.dumps(document))
    for path, _ in used:
        owner, _, key = path.rpartition("/")
        pointer_value(before, owner)[key] = baseline[path]["value"]
    assert not copies(before)
    vocabulary = load_vocabulary(shop.library, document["vocabulary"])
    for scope, state in scopes(document, vocabulary):
        assert (resolve(document, vocabulary, scope, state)["properties"]
                == resolve(before, vocabulary, scope, state)["properties"]), (scope, state)
    for path, name in references(treatment(before)):
        assert resolved(document, reference(pointer_value(document, path))) == resolved(before, name), path
    # Hand-read anchors, so that two wrong documents can't agree with each other.
    for role, size in (("title", "24px"), ("body", "16px"), ("media", "16px"), ("action", "16px"), ("control", "16px")):
        for emphasis in document["roles"][role].values():
            assert resolved(document, reference(emphasis["font-size"])) == ("dimension", size), role
    for role in ("body", "subtext", "label", "caption", "media", "action", "control"):
        for emphasis in document["roles"][role].values():
            assert resolved(document, reference(emphasis["line-height"])) == ("number", 1.5), role
    assert shop.run("resolve", LANGUAGE, "form.action")["properties"]["font-size"]["value"] == "16px"


# Done 3: applying again changes nothing.

def test_applying_again_leaves_the_draft_byte_for_byte(shop):
    first = shop.draft_path("working.json").read_bytes()
    assert copies(json.loads(first)), "No stand-in is used"
    for _ in range(2):
        shop.apply()
        assert shop.draft_path("working.json").read_bytes() == first
    shop.save()
    assert_clean(shop.check())


# Done 4: a withdrawn mapping.

def without(shop, *subjects):
    for subject in subjects:
        shop.gap(subject)
    shop.certify({subject: wanted for subject, wanted in shop.mappings.items() if subject not in subjects})


def test_a_withdrawn_mapping_leaves_no_stand_in_that_nothing_needs(shop):
    first = shop.draft_file("working.json")
    assert "css.leading-body" in assert_copies(shop, first).values()
    without(shop, "css.leading-body")
    shop.apply()
    document = shop.draft_file("working.json")
    assert "css.leading-body" not in assert_copies(shop, document).values()
    # The places go back to the token that they named before the copy.
    for role in ("subtext", "media", "control"):
        assert document["roles"][role]["neutral"]["line-height"] == "{css.leading-body}"
    shop.save()
    assert_clean(shop.check())

    without(shop, "css.leading-body", "css.text-size-body", "css.text-size-title")
    shop.apply()
    bare, _ = shop.save()
    assert own_groups(bare) == [] and not copies(bare)
    assert not any("stand-in" in path for path in shop.draft_file("provenance.json"))
    assert bare["roles"]["action"]["neutral"]["font-size"] == "{css.text-size-body}"
    assert_clean(shop.check())

    for subject in TYPE:
        shop.accept(subject)
    shop.certify(shop.mappings)
    shop.apply()
    assert shop.draft_file("working.json") == first


def test_a_draft_that_needs_no_copy_has_no_empty_group(tmp_path):
    shop = css_shop(tmp_path / "shop", BODY_FONT)
    without(shop, *TYPE)
    shop.draft()
    document, _ = shop.save()
    assert own_groups(document) == []
    assert_clean(shop.check())
    # Mapped later, the same draft gets its copies.
    for subject in TYPE:
        shop.accept(subject)
    shop.certify(shop.mappings)
    shop.apply()
    document, _ = shop.save()
    assert_copies(shop, document)
    assert_clean(shop.check())


# Done 4 and 3 together: an interrupted apply must not strand or rename the group.

def interrupt(shop, filename, after):
    target, replace, replaced = shop.draft_path(filename), os.replace, set()

    def cut(source, destination, **kwargs):
        if destination == target and (after is None or shop.draft_path(after) in replaced):
            raise KeyboardInterrupt("interrupted placement")
        result = replace(source, destination, **kwargs)
        replaced.add(destination)
        return result

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(os, "replace", cut)
        with pytest.raises(KeyboardInterrupt, match="interrupted placement"):
            shop.apply()


@pytest.mark.parametrize("filename, after", [
    ("working.json", None), ("provenance.json", "working.json"), ("state.json", None), ("state.json", "provenance.json"),
])
@pytest.mark.parametrize("step", ["first-needed-now", "needed-again", "no-longer-needed"])
def test_an_apply_after_an_interrupted_one_ends_where_it_would_have(shop, tmp_path, step, filename, after):
    wanted = shop.draft_file("working.json")
    assert copies(wanted), "No stand-in is used"
    if step == "first-needed-now":
        # A draft from before the sizes were mapped has never held a copy.
        shop = css_shop(tmp_path / "late", BODY_FONT)
        without(shop, *TYPE)
        shop.draft()
    elif step == "needed-again":
        without(shop, *TYPE)
        shop.apply()
    if step == "no-longer-needed":
        without(shop, *TYPE)
    else:
        for subject in TYPE:
            shop.accept(subject)
        shop.certify(shop.mappings)
    interrupt(shop, filename, after)
    shop.apply()
    document = shop.draft_file("working.json")
    if step == "no-longer-needed":
        assert own_groups(document) == [] and not copies(document)
        assert document["roles"]["action"]["neutral"]["font-size"] == "{css.text-size-body}"
    else:
        assert own_groups(document) == ["stand-in"]
        assert document["roles"] == wanted["roles"] and document["components"] == wanted["components"]
        assert document["style"]["stand-in"] == wanted["style"]["stand-in"]
        assert_copies(shop, document)
    shop.save()
    assert_clean(shop.check())


# Done 5 and 7: what a person wrote in the saved language.

@pytest.mark.parametrize("path, name", [
    ("/roles/body/muted/color", "css.text-danger"),
    ("/roles/action/neutral/font-size", "css.text-size-body"),
    ("/roles/title/neutral/font-size", "css.text-danger"),
    ("/roles/title/neutral/font-size", "css.font-body"),
    ("/roles/title/neutral/font-family", "css.text-size-title"),
    ("/roles/body/neutral/line-height", "css.text-size-body"),
    ("/components/page-shell/properties/max-width", "css.text-size-title"),
], ids=["danger-for-muted", "body-size-for-action", "colour-as-size", "the-one-family-as-size", "size-as-family",
        "size-as-line-height", "size-as-width"])
def test_a_wrong_use_that_a_person_wrote_is_still_a_violation(shop, path, name):
    assert_clean(shop.check())
    document = person_writes(shop, **{path: name})
    assert_reported(shop, document, path)


def test_an_alias_does_not_hide_what_a_person_wrote(shop):
    assert_clean(shop.check())
    document = shop.read(LANGUAGE)
    document["style"]["mine"] = {"quiet": {"$type": "color", "$value": "{css.text-danger}"}}
    shop.write(document)
    document = person_writes(shop, **{"/roles/body/muted/color": "mine.quiet"})
    assert_reported(shop, document, "/roles/body/muted/color")


# "Inferred" decides: a place that a person or a source settled in the draft is left alone.

PLACE = "/roles/subtext/neutral/font-size"  # No mapping places it, and the first draft gives it a value of its own.


def settle(shop, name, record, at=PLACE):
    working, provenance = shop.draft_file("working.json"), shop.draft_file("provenance.json")
    assert PLACE not in shop.draft_file("state.json")["meaning"]["baseline"]
    working["roles"]["subtext"]["neutral"]["font-size"] = "{" + name + "}"
    provenance.pop(PLACE, None)
    if record:
        provenance[at] = record
    shop.write_draft_file("working.json", working)
    shop.write_draft_file("provenance.json", provenance)


def record(shop, kind):
    artifact = shop.draft_file("state.json")["artifacts"][0]
    return {"chosen": {"kind": "chosen", "choice": "answer-1"},
            "source": {"kind": "source", "artifact": artifact, "location": "json:/css/text-size-title"},
            "inferred": {"kind": "inferred", "method": "Measured", "inputs": [artifact]}, "absent": None}[kind]


@pytest.mark.parametrize("kind", ["chosen", "source"])
@pytest.mark.parametrize("at", [PLACE, "/roles/subtext/neutral"], ids=["own-record", "record-above"])
def test_a_settled_reference_is_left_alone_and_reported(shop, kind, at):
    settle(shop, "css.text-size-title", record(shop, kind), at)
    for _ in range(2):
        shop.apply()
        assert pointer_value(shop.draft_file("working.json"), PLACE) == "{css.text-size-title}"
    document, _ = shop.save()
    assert copies(document), "No stand-in is used"
    if at == PLACE:
        assert_reported(shop, document, PLACE)
    else:
        # The record above may settle the treatment's other places too.
        assert PLACE in {finding["pointer"] for finding in violations(shop.check(code=1))}


@pytest.mark.parametrize("kind", ["inferred", "absent"])
def test_an_inferred_reference_gets_a_copy_and_comes_back(shop, kind):
    settle(shop, "css.text-size-title", record(shop, kind))
    shop.apply()
    document, _ = shop.save()
    name = reference(pointer_value(document, PLACE))
    assert assert_copies(shop, document)[name] == "css.text-size-title"
    assert resolved(document, name) == ("dimension", "24px")
    assert_clean(shop.check())
    without(shop, "css.text-size-title")
    shop.apply()
    assert pointer_value(shop.draft_file("working.json"), PLACE) == "{css.text-size-title}"


# Done 6: two families.

def test_with_two_families_the_draft_is_accepted_and_a_swap_is_reported(tmp_path):
    shop = css_shop(tmp_path / "shop", BODY_FONT, HEADING_FONT)
    shop.draft()
    document, _ = shop.save()
    assert_clean(shop.check())
    assert document["roles"]["title"]["neutral"]["font-family"] == "{css.font-heading}"
    assert document["roles"]["body"]["neutral"]["font-family"] == "{css.font-body}"
    # Any other role holds a copy of a family, still a list of names.
    assert_copies(shop, document)
    for role in document["roles"].values():
        for emphasis in role.values():
            assert resolved(document, reference(emphasis["font-family"])) in [
                ("fontFamily", ["Inter", "sans-serif"]), ("fontFamily", ["Georgia", "serif"])]
    swap = {"/roles/title/muted/font-family": "css.font-body", "/roles/body/neutral/font-family": "css.font-heading"}
    document = person_writes(shop, **swap)
    assert_reported(shop, document, *swap)


def test_one_mapped_family_serves_every_role_even_when_a_person_says_so(shop):
    document = person_writes(shop, **{"/roles/caption/neutral/font-family": "css.font-body"})
    assert document["roles"]["caption"]["neutral"]["font-family"] == "{css.font-body}"
    assert_clean(shop.check())


@pytest.mark.parametrize("how", ["not-mapped", "not-held"])
def test_a_second_family_counts_only_if_it_is_mapped_and_held(tmp_path, how):
    shop = css_shop(tmp_path / "shop", BODY_FONT, HEADING_FONT)
    if how == "not-mapped":
        without(shop, "css.font-heading")
    shop.draft()
    document, _ = shop.save()
    for path, name in list(references(document["roles"], "/roles")):
        if path.endswith("/font-family"):
            owner, _, key = path.rpartition("/")
            pointer_value(document, owner)[key] = "{css.font-body}"
    if how == "not-held":
        del document["style"]["css"]["font-heading"]
    shop.write(document)
    assert_clean(shop.check())


# Done 8: a source with groups of the same name, and with an alias to a mapped token.

NUMBER_TWO = {"v1": {"$type": "dimension", "$value": "3px"}, "v2": {"$type": "color", "$value": "#abcdef"}}


def dtcg_shop(root, *groups):
    shop = new_shop(root)
    source = {"font": {"body": {"$type": "fontFamily", "$value": ["Inter", "sans-serif"]}},
              "size": {"$type": "dimension", "body": {"$value": "16px"}, "title": {"$value": "24px"},
                       "plain": {"$value": "{size.body}"}},
              "leading": {"body": {"$type": "number", "$value": 1.5}},
              "text": {"$type": "color", "default": {"$value": "#1b1f24"}, "danger": {"$value": "#cf222e"}},
              "bg": {"default": {"$type": "color", "$value": "#ffffff"}},
              **{group: NUMBER_TWO for group in groups}}
    path = shop.project / "shop.tokens.json"
    path.write_text(json.dumps(source))
    found = {item["subject"] for item in shop.discover(path, "dtcg")["mappings"]}
    shop.mappings = {"font.body": BODY_FONT[2], "size.body": TYPE["css.text-size-body"][1],
                     "size.title": TYPE["css.text-size-title"][1], "leading.body": TYPE["css.leading-body"][1],
                     "text.default": COLOURS["css.text-default"][1], "text.danger": COLOURS["css.text-danger"][1],
                     "bg.default": COLOURS["css.bg-default"][1]}
    assert set(shop.mappings) < found
    for subject in found - set(shop.mappings):
        shop.gap(subject)
    shop.certify(shop.mappings)
    shop.draft()
    return shop


@pytest.mark.parametrize("groups, chosen", [
    (("stand-in",), "stand-in-2"), (("stand-in", "stand-in-2"), "stand-in-3"), (("stand-in-2",), "stand-in"),
], ids=["one-taken", "two-taken", "only-the-second-taken"])
def test_a_sources_own_stand_in_group_is_kept_unchanged(tmp_path, groups, chosen):
    shop = dtcg_shop(tmp_path / "shop", *groups)
    first = shop.draft_path("working.json").read_bytes()
    document, _ = shop.save()
    own = {group: document["style"][group] for group in groups}
    for group in groups:
        for name, node in NUMBER_TWO.items():
            assert resolved(document, f"{group}.{name}") == (node["$type"], node["$value"])
    assert own_groups(document) == sorted((*groups, chosen))
    assert_copies(shop, document, chosen)
    assert chosen in shop.draft_file("state.json")["meaning"].values()
    assert_clean(shop.check())
    shop.apply()
    assert shop.draft_path("working.json").read_bytes() == first
    without(shop, "size.body", "size.title", "leading.body")
    shop.apply()
    document = shop.draft_file("working.json")
    assert own_groups(document) == sorted(groups)
    assert {group: document["style"][group] for group in groups} == own


def test_the_name_of_the_group_is_kept_with_the_draft(shop):
    assert "stand-in" in shop.draft_file("state.json")["meaning"].values()


def test_a_copy_of_an_alias_holds_the_final_value(tmp_path):
    shop = dtcg_shop(tmp_path / "shop")
    settle(shop, "size.plain", record(shop, "inferred"))
    shop.apply()
    document, _ = shop.save()
    assert token(document, "size.plain")["$value"] == "{size.body}"
    name = reference(pointer_value(document, PLACE))
    assert token(document, name)["$value"] == "16px"
    assert assert_copies(shop, document)[name] == "size.plain"
    assert_clean(shop.check())


# A copy is the tool's own doing, so no fact is named for it.

def test_the_provenance_of_a_copied_place_names_no_kinbase_fact(shop):
    document, published = shop.save()
    private = shop.draft_file("provenance.json")
    assert "kinbase:fact-meaning-1" in json.dumps(private["/roles/body/neutral/font-size"])  # a real placement does
    used = copies(document)
    assert used, "No stand-in is used"
    for path, _ in used:
        for records in (private, published):
            # The nearest record at or above a place is the one that describes it.
            owner = path
            while owner and owner not in records:
                owner = owner.rpartition("/")[0]
            found = records[owner]
            assert "kinbase:" not in json.dumps(found) and found.get("standing") != "certified", (path, found)
