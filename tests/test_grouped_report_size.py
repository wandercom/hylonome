"""Offline regression for grouped observation redundancy (issue #11)."""
import json
import tempfile
import unittest
from pathlib import Path

from kinbase_design.checks.grouping import group_rendered
from kinbase_design.config import MAX_JSON_BYTES
from kinbase_design.findings import report
from kinbase_design.storage import read_json, write_json


def finding(observed, index, **overrides):
    return {
        "type": "violation", "rule": "contrast", "target": "body",
        "file": "working.json", "pointer": "", "observed": observed,
        "expected": "readable", "message": "Synthetic contrast observation",
        "measured": index, "threshold": 4.5, "page": "synthetic",
        "width": 1280, "screenshot": "synthetic.png", **overrides,
    }


class GroupedReportSize(unittest.TestCase):
    def test_repeated_document_fits_original_limit(self):
        document = {"synthetic": "x" * 490_000}
        originals = [finding(document, i) for i in range(31)]
        grouped = group_rendered(originals)
        self.assertEqual(len(grouped), 1)
        self.assertEqual(grouped[0]["observed"], document)
        self.assertEqual(len(grouped[0]["evidence"]), 31)
        self.assertEqual([entry["measured"] for entry in grouped[0]["evidence"]], list(range(31)))
        self.assertTrue(all(item["observed"] == document for item in originals))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.json"
            write_json(path, report("synthetic", grouped))
            self.assertLess(path.stat().st_size, MAX_JSON_BYTES)
            saved = read_json(path)
            self.assertFalse(saved["accepted"])
            self.assertTrue(all("observed" not in entry for entry in saved["findings"][0]["evidence"]))
            with self.assertRaisesRegex(ValueError, "JSON exceeds size limit"):
                write_json(path, {"distinct": "x" * MAX_JSON_BYTES})

    def test_distinct_observations_or_references_remain_explicit(self):
        original = finding({"v": 1}, 1)
        variants = [original, finding({"v": True}, 2),
                    finding({"v": 1}, 3, pointer="/other"),
                    finding(None, 4), finding({"v": 1}, 5, file="other.json")]
        item = group_rendered(variants)[0]
        self.assertNotIn("observed", item["evidence"][0])
        for evidence, source in zip(item["evidence"][1:], variants[1:]):
            self.assertIn("observed", evidence)
            self.assertEqual(json.dumps(evidence["observed"], sort_keys=True),
                             json.dumps(source["observed"], sort_keys=True))

    def test_equal_python_values_are_distinct_json_observations(self):
        original = finding({"v": "original"}, 0)
        variants = [finding({"v": True}, 1), finding({"v": 1}, 1),
                    finding({"v": None}, 1), finding({"v": False}, 1),
                    finding({"v": 0}, 1)]
        result = group_rendered([original, *variants, *variants])[0]
        self.assertEqual(len(result["evidence"]), 6)
        self.assertNotIn("observed", result["evidence"][0])
        self.assertEqual(
            [json.dumps(e["observed"], sort_keys=True) for e in result["evidence"][1:]],
            [json.dumps(v["observed"], sort_keys=True) for v in variants],
        )

    def test_word_break_locations_and_single_evidence_still_preserved(self):
        item = finding({"v": 1}, 1, rule="word-break")
        other = finding({"v": 1}, 1, rule="word-break", width=320, screenshot="mobile.png")
        grouped = group_rendered([item, other])[0]
        self.assertEqual([entry["width"] for entry in grouped["evidence"]], [1280, 320])
        self.assertEqual(len(grouped["occurrences"]), 2)
        self.assertNotIn("evidence", group_rendered([item, item])[0])
