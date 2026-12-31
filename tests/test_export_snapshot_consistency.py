"""B10: a revision committed after adapter generation must not relabel an export."""

import copy
import json
import re
import shutil

import pytest

from kinbase_design.export import export, export_files
from kinbase_design.export.adapters import Adapter
from kinbase_design.language import resolve
from kinbase_design.language.revisions import revise
from kinbase_design.render import InvalidLanguage
from kinbase_design.verify import load_reference
from tests.m1_support import replace_asset_bytes, token
from tests.support import FIXTURES, LibraryCase, pointer_value
from tests.test_m4_export import export_headers
from tests.test_render_styles import declarations
from tests.test_versions_assets import expected_hash


def export_during_revision(library, language, monkeypatch, identity, adapter, changes, builder=None):
    document = {**language, "id": identity, "name": identity.title()}
    library.write(document)
    shutil.copytree(library.path(language["id"]).parent / "assets", library.path(identity).parent / "assets")
    before = expected_hash(document)
    output = library.project / "export"
    build = Adapter.files

    def build_then_revise(self, document, vocabulary, reference, builder=None):
        files = build(self, document, vocabulary, reference, builder)
        patch.undo()  # Interrupt only the first build, even if the export builds again.
        revision = revise(library.library, identity, changes, expected_version=before)
        assert revision["accepted"] and revision["changed"], revision
        return files

    with monkeypatch.context() as patch:
        patch.setattr(Adapter, "files", build_then_revise)
        receipt = export(library.library, identity, adapter, output, builder=builder)

    current = library.read(identity)
    for pointer, value in changes.items():
        assert pointer_value(current, pointer) == value
    files = {str(path.relative_to(output)): path.read_bytes() for path in output.rglob("*") if path.is_file()}
    assert receipt["out"] == str(output.resolve())
    assert receipt["files"] == sorted(files)
    assert receipt["adapter"] == export_headers(files, identity + "@" + before, adapter)
    return receipt, files


def test_reed_receipt_identifies_the_ink_in_tokens_css(library, language, monkeypatch):
    receipt, files = export_during_revision(library, language, monkeypatch, "reed", "generic",
                                            {"/style/color/ink/$value": "#654321"})
    assert re.findall(rb"--kd-color-ink:\s*([^;]+);", files["tokens.css"]) == [b"#123456"]
    assert receipt["language"] == "reed@" + expected_hash(language)


def test_dune_receipt_dtcg_metadata_and_theme_identify_the_same_spacing(library, language, monkeypatch):
    language["components"]["hero"]["properties"]["gap"] = token(language, "space", "base", "dimension", "8px")
    receipt, files = export_during_revision(library, language, monkeypatch, "dune", "dtcg-tailwind",
                                            {"/style/space/base/$value": "16px"})
    tokens = json.loads(files["tokens.json"])
    assert tokens["space"]["base"]["$value"] == {"value": 8, "unit": "px"}
    assert set(re.findall(rb"--spacing-base:\s*([^;]+);", files["theme.css"])) == {b"8px"}
    assert b"--kd-space-base: 8px;" in files["theme.css"]
    assert receipt["language"] == tokens["$extensions"]["kinbase-design"]["language"]


def test_fern_receipt_resolves_the_exported_title_while_current_advances(library, language, vocabulary, monkeypatch):
    language["roles"]["title"]["neutral"]["font-size"] = token(language, "type", "title", "dimension", "28px")
    receipt, files = export_during_revision(library, language, monkeypatch, "fern", "generic",
                                            {"/style/type/title/$value": "36px"})
    title = declarations(files["roles.css"].decode(), ".kd-role-title-neutral")
    assert title["font-size"] == "var(--kd-type-title)"
    assert b"--kd-type-title: 28px;" in files["tokens.css"]
    _, archived, _ = load_reference(library.library, receipt["language"])
    current = resolve(library.read("fern"), vocabulary, "hero.title")
    pinned = resolve(archived, vocabulary, "hero.title")
    assert current["properties"]["font-size"]["value"] == "36px"
    assert pinned["properties"]["font-size"]["value"] == "28px"
    assert receipt["language"] == "fern@" + expected_hash(language)


def test_cove_receipt_rebuilds_every_exported_byte(library, language, tmp_path, monkeypatch):
    language["roles"]["body"]["neutral"]["color"] = token(language, "color", "body", "color", "#223344")
    builder = {"name": "Kinbase Design", "version": "1.2.3"}
    receipt, files = export_during_revision(library, language, monkeypatch, "cove", "dtcg-tailwind",
                                            {"/style/color/body/$value": "#445566"}, builder=builder)
    assert b"--color-body: #223344;" in files["theme.css"]
    assert json.loads(files["tokens.json"])["$extensions"]["kinbase-design"]["builder"] == builder
    assert receipt["builder"] == builder
    identity, archived, _ = load_reference(library.library, receipt["language"])
    # Stage only the pinned document and its package, leaving the edited working copy intact.
    isolated = LibraryCase(library.project, tmp_path / "archived", library.workspace)
    isolated.write(archived)
    shutil.copytree(library.library / "vocabulary", isolated.library / "vocabulary")
    shutil.copytree(library.path(identity).parent / "assets", isolated.path(identity).parent / "assets")
    assert export_files(isolated.library, identity, "dtcg-tailwind", builder=receipt["builder"]) == files


def test_export_keeps_the_original_asset_and_notice_during_replacement(library, language, monkeypatch):
    language["assets"]["fixture-logo"]["meta"] = {"notices": ["Original mark"]}
    replacement = copy.deepcopy(language)
    replace_asset_bytes(library, replacement, "fixture-logo", "primary", (FIXTURES / "viewbox-image.svg").read_bytes())
    replacement["assets"]["fixture-logo"]["meta"]["notices"] = ["Replacement mark"]
    _, files = export_during_revision(library, language, monkeypatch, "pine", "generic",
                                      {"/assets/fixture-logo": replacement["assets"]["fixture-logo"]})
    assert files["assets/fixture-logo-primary.svg"] == (FIXTURES / "mark.svg").read_bytes()
    assert b"Original mark" in files["ATTRIBUTION.txt"]
    assert b"Replacement mark" not in files["ATTRIBUTION.txt"]


def test_export_mints_a_version_even_without_a_revision(library, language, tmp_path):
    # A revision archives both versions itself, so interrupted exports alone cannot prove minting.
    receipt = export(library.library, language["id"], "generic", tmp_path / "export")
    assert receipt["language"] == language["id"] + "@" + expected_hash(language)
    _, archived, _ = load_reference(library.library, receipt["language"])
    assert expected_hash(archived) == expected_hash(language)


@pytest.mark.parametrize("destination", ["..", ".", "languages", "languages/tidal", "vocabulary", "vocabulary/v1"])
def test_export_rejects_protected_destinations(library, language, destination):
    output = library.library / destination
    with pytest.raises(ValueError, match="must not overwrite"):
        export(library.library, language["id"], "generic", output)
    assert not (output / "tokens.css").exists()


def test_export_rejects_an_invalid_language(library, language, tmp_path):
    language["style"]["color"]["ink"]["$value"] = "not-a-color"
    library.write(language)
    output = tmp_path / "export"
    with pytest.raises(InvalidLanguage):
        export(library.library, language["id"], "generic", output)
    assert not output.exists()


def test_export_rejects_an_unknown_adapter(library, language, tmp_path):
    output = tmp_path / "export"
    with pytest.raises(ValueError, match="Unknown export adapter"):
        export(library.library, language["id"], "unknown", output)
    assert not output.exists()
