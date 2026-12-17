"""確認本機設定表查詢只讀取所選組別與模組。"""
import unittest
from unittest.mock import Mock

from sample import Example
from catalog import BY_TABLE
from connection import Failure
from query import View
from snapshot import mask_rows
from stages import STAGES
from storage import DiskRows


def entry(rows):
    return dict(rows=rows, time="2026-12-16", cut=False, error="", changes=None)


class ScopedSearchTests(unittest.TestCase):
    def test_catalog_without_snapshot(self):
        view = View(None)
        self.assertEqual(set(view.search({})), set(BY_TABLE))
        for stage, specs in STAGES.items():
            with self.subTest(stage=stage):
                self.assertEqual(set(view.search({"stage": stage})), {s.table for s in specs})
        self.assertEqual(view.search({"q": "NRIV", "stage": "modules"}), {})
        self.assertNotIn("NRIV", view.search({}))
        with self.assertRaises(Failure):
            view.search({"stage": "bulk", "module": "FI"})
        self.assertEqual(view.search({"q": "OB52", "stage": "", "module": ""}),
                         view.search({"q": "OB52"}))

    def test_search_skips_disks_outside_selected_scope(self):
        data = {}
        for table in ("T005", "T006", "T001"):
            rows = DiskRows(BY_TABLE[table], None, 1)
            rows.search = Mock(return_value=(1, True))
            data[table] = entry(rows)
        hits = View({"data": data}).search({"q": "ZDEMO012", "stage": "modules", "module": "FI"})
        self.assertEqual(hits, {"T005": {"count": 1, "filter": "zdemo012", "exact": True}})
        data["T005"]["rows"].search.assert_called_once_with(["zdemo012"])
        for table in ("T006", "T001"):
            data[table]["rows"].search.assert_not_called()

    def test_scoped_search_respects_visible_values(self):
        rows, _ = Example(None).read(BY_TABLE["T005"])
        rows[0]["LAND1"] = "ZDEMO012"
        hidden = mask_rows(rows, lambda _, value: "ABCD1234" if value == "ZDEMO012" else "", "T005")
        raw = View({"data": {"T005": entry(rows)}})
        masked = View({"data": {"T005": entry(hidden)}})
        query = dict(q="T005 ZDEMO012", stage="modules", module="FI")
        self.assertEqual(raw.search(query)["T005"]["filter"], "zdemo012")
        self.assertEqual(masked.search(query), {})
        self.assertTrue(masked.search(dict(query, q="ABCD1234"))["T005"]["exact"])

    def test_invalid_scope_does_not_broaden_search(self):
        view = View(None)
        for key in ("stage", "module"):
            for invalid in ("unknown", [], {}, 0, False, None):
                with self.subTest(key=key, value=invalid), self.assertRaises(Failure):
                    view.search({key: invalid})
