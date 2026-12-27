"""Versioned design evidence remains attributable after a local revision."""
import json
from tests.content_support import content_library
from tests.test_versions_assets import expected_hash


def test_revision_retains_untouched_source_and_restore_keeps_original(content_library):
    language = "harbor"
    previous = content_library.read(language)
    version = expected_hash(previous)
    root = content_library.path(language).parent / "provenance"
    root.mkdir()
    records = {
        "/style/color": {"kind": "source", "artifact": "artifact-fixture", "location": "/tokens/color"},
        "/style/color/paper/$value": {"kind": "chosen", "method": "Visual choice paper"}
    }
    (root / (version + ".json")).write_text(json.dumps(records))
    receipt = content_library.json("revise-language", language, "--changes",
                                    json.dumps({"/style/color/paper/$value": "#fefefe"}),
                                    "--reason", "Refine paper")
    result = json.loads((root / (receipt["version"] + ".json")).read_text())
    assert result["/style/color/paper/$value"] == {"kind": "chosen", "method": "Visual choice revise-language"}
    assert result["/style/color/ink/$value"] == records["/style/color"]
    restored = content_library.json("restore-language", language, version, "--reason", "Restore original")
    assert restored["version"] == version
    assert json.loads((root / (version + ".json")).read_text()) == records


def test_asset_save_retains_untouched_provenance(content_library, tmp_path):
    language = "harbor"
    version = expected_hash(content_library.read(language))
    root = content_library.path(language).parent / "provenance"
    root.mkdir()
    record = {"kind": "source", "artifact": "artifact-fixture", "location": "/tokens/color"}
    (root / (version + ".json")).write_text(json.dumps({"/style/color": record}))
    source = tmp_path / "sample-logo.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" fill="#123456"/></svg>')
    artifact = content_library.json("import-artifact", "--file", source)["artifact"]
    content_library.json("promote", language, "--artifact", artifact, "--asset-id", "test-logo",
                         "--kind", "logo", "--variant", "primary")
    result = json.loads((root / (expected_hash(content_library.read(language)) + ".json")).read_text())
    assert result["/style/color/ink/$value"] == record
    assert result["/assets/test-logo/variants/primary/file"] == {"kind": "chosen", "method": "Visual choice asset"}


def test_previous_missing_provenance_gets_honest_records(content_library):
    language = "harbor"
    root = content_library.path(language).parent / "provenance"
    assert not root.exists()
    receipt = content_library.json("revise-language", language, "--changes",
                                    json.dumps({"/style/color/paper/$value": "#fefefe"}))
    result = json.loads((root / (receipt["version"] + ".json")).read_text())
    assert result["/style/color/paper/$value"]["kind"] == "chosen"
    assert result["/style/color/ink/$value"] == {
        "kind": "inferred", "method": "No prior recorded design evidence"}


def test_canonical_numeric_equivalence_preserves_evidence(content_library):
    language = "harbor"
    previous = content_library.read(language)
    root = content_library.path(language).parent / "provenance"
    root.mkdir()
    record = {"kind": "source", "artifact": "artifact-fixture", "location": "/font/regular"}
    (root / (expected_hash(previous) + ".json")).write_text(
        json.dumps({"/style/font/regular/$value": record}))
    receipt = content_library.json("revise-language", language, "--changes",
                                    json.dumps({"/style/color/paper/$value": "#fefefe",
                                                "/style/font/regular/$value": 400.0}))
    result = json.loads((root / (receipt["version"] + ".json")).read_text())
    assert result["/style/font/regular/$value"] == record


def test_large_shared_provenance_uses_ingest_byte_budget(content_library):
    from kinbase_design.storage import save_language
    language = "harbor"
    previous = content_library.read(language)
    previous["style"]["synthetic"] = {
        f"token-{i}": {"$type": "color", "$value": "#123456"} for i in range(15000)}
    version = save_language(content_library.library, language, previous)["version"]
    root = content_library.path(language).parent / "provenance"
    root.mkdir(exist_ok=True)
    records = {f"/style/synthetic/token-{i}/$value": {
        "kind": "source", "artifact": "artifact-fixture",
        "location": f"/synthetic/tokens/{i}/" + "segment/" * 35} for i in range(15000)}
    path = root / (version + ".json")
    path.write_text(json.dumps(records))
    assert path.stat().st_size > 4 * 1024 * 1024
    previous["style"]["color"]["paper"]["$value"] = "#fefefe"
    receipt = save_language(content_library.library, language, previous)
    result = json.loads((root / (receipt["version"] + ".json")).read_text())
    assert result["/style/synthetic/token-14999/$value"] == records["/style/synthetic/token-14999/$value"]


def test_failed_working_save_does_not_leave_new_provenance(content_library, monkeypatch):
    import copy
    import pytest
    from kinbase_design import storage
    language = "harbor"
    previous = content_library.read(language)
    candidate = copy.deepcopy(previous)
    candidate["style"]["color"]["paper"]["$value"] = "#fefefe"
    root = content_library.path(language).parent / "provenance"
    root.mkdir()
    (root / (expected_hash(previous) + ".json")).write_text(json.dumps({
        "/style/color": {"kind": "source", "artifact": "artifact-fixture", "location": "/tokens/color"}}))
    new_path = root / (expected_hash(candidate) + ".json")
    before = content_library.path(language).read_bytes()
    def fail(*args):
        raise OSError("Synthetic working write failure")
    monkeypatch.setattr(storage, "save_working", fail)
    with pytest.raises(OSError, match="Synthetic working"):
        storage.save_language(content_library.library, language, candidate)
    assert not new_path.exists()
    assert content_library.path(language).read_bytes() == before
