"""元件版本、DDIC 投影與快照隔離測試。來源一律為本機測例。"""
import unittest
from unittest.mock import Mock, patch
from dataclasses import replace

from sample import fixture, Example
from profile_sample import SampleSystem
from blueprint_query import Application, main
from catalog import BY_TABLE, ALL_SPECS, FINSC_TABLES
from connection import ADT, Settings, Failure, TableFailure
from query import View
from guide import reference
from sap_profile import Plan, product, detect, required_fields
from snapshot import load, refresh, masked_view
from stages import estimates
from storage import DiskRows


class ProfileTests(unittest.TestCase):
    def setUp(self):
        folder = fixture()
        self.root = folder.__enter__()
        self.addCleanup(folder.__exit__, None, None, None)
        self.cfg = Settings("https://example.invalid", "000", "demo", "sample", key_date="2026-12-16")
        self.local = self.root / "local"
        self.sap = SampleSystem()

    def update(self, stage="core"):
        self.sap.calls.clear()
        snap = refresh(self.cfg, local=self.local, factory=self.sap.factory, stage=stage)
        saved = load(self.cfg, self.local)
        self.assertEqual(snap["id"], saved["id"])
        self.assertEqual(saved["system"], snap["system"])
        return saved

    @property
    def sent(self):
        return {q.split(" FROM ")[1].split()[0] for q in self.sap.calls}

    def select(self, table):
        return next(q for q in self.sap.calls if f" FROM {table} " in q and "AS NROWS" not in q)

    def test_ecc_stages_and_ledger_links(self):
        core = self.update()
        self.assertEqual(core["system"]["label"], "SAP ECC 6.0 EHP8")
        self.assertFalse({"T881", "T882G", "FINSC_LEDGER", "TADIR"} & self.sent)
        self.assertEqual(len(View(core).tables), 456)
        self.assertEqual(estimates(core)[1]["tables"], 361)
        self.assertEqual(estimates(core)[1]["excluded"], 6)
        not_applicable = [t for t in View(core).tables if t["skipped"]]
        self.assertEqual({t["table"] for t in not_applicable}, FINSC_TABLES)
        self.assertFalse(any(t["time"] for t in not_applicable))
        snap = self.update("modules")
        self.assertFalse(FINSC_TABLES & self.sent)
        self.assertTrue({"T881", "T882G"} <= self.sent)
        self.assertEqual(set(snap["history"][0]["skipped"]), FINSC_TABLES)
        self.assertEqual(snap["history"][0]["errors"], [])
        self.assertEqual(estimates(snap)[1]["ready"], 355)
        self.assertTrue(estimates(snap)[1]["complete"])
        view = View(snap)
        self.assertIn("T881", view.search({"stage": "modules", "q": "分類帳主檔"}))
        self.assertIn("T882G", view.search({"q": "T882G"}))
        self.assertTrue(any("T881" in e["tables"] for e in reference(view)["entries"]))
        refs = view.details({"table": "T882G"})["refs"][0]
        self.assertEqual(refs["RBUKRS"], "T001:BUKRS:0")
        self.assertEqual(refs["RLDNR"], "T881:RLDNR:0")
        masked = View(masked_view(self.cfg, snap, self.local))
        self.assertEqual(masked.details({"table": "T882G"})["refs"][0], refs)
        self.assertNotEqual(masked.rows("T882G")[0]["RBUKRS"], "1000")
        custom = self.update("custom")
        self.assertNotIn("T881", self.sent)
        self.assertEqual(custom["stages"]["modules"], snap["stages"]["modules"])
        self.assertEqual(custom["history"][0]["errors"], [])

    def test_s4core_wins_and_no_ecc_tables(self):
        self.sap.components.update(S4CORE="107")
        self.cfg = replace(self.cfg, limit=1)
        self.assertEqual(self.update()["system"]["family"], "s4")
        snap = self.update("modules")
        self.assertEqual(len(View(snap).tables), 454)
        self.assertFalse({"T881", "T882G"} & self.sent)
        self.assertTrue(FINSC_TABLES <= self.sent)
        self.assertTrue(estimates(snap)[1]["complete"])
        self.assertNotIn("T881", View(snap).search({"q":"T881"}))
        with self.assertRaises(Failure):
            View(snap).details({"table":"T881"})

    def test_validated_versions_not_inferred_from_basis(self):
        for appl, expected in (("617","EHP7"), ("616","EHP6"), ("606","EHP6"), ("600","6.0")):
            self.sap.components = {"SAP_APPL":appl, "SAP_BASIS":"740"}
            self.assertTrue(detect(self.sap.factory(self.cfg))["label"].endswith(expected))
        for data in ({"SAP_BASIS":"750"}, {}, {"SAP_APPL":"500"}, {"S4CORE":"<tag>"}, {"S4CORE":"000"},
                     {"SAP_APPL":"600", "UNEXPECTED":"777"}):
            self.sap.components = data
            info = detect(self.sap.factory(self.cfg))
            self.assertEqual(info["family"], "unknown")
            self.assertTrue(info["notice"])
            self.assertNotIn("<tag>", str(info))

    def test_missing_field_missing_join_and_empty_table(self):
        self.sap.schema["T001"].remove("XPROD")
        self.sap.schema["T001"].add("EXTRA_CUSTOMER_FIELD")
        del self.sap.schema["TVKOT"]
        del self.sap.schema["/SCWM/T300"]
        snap = self.update()
        sql = self.select("T001")
        self.assertNotIn("XPROD", sql)
        self.assertNotIn("EXTRA_CUSTOMER_FIELD", sql)
        self.assertNotIn("JOIN", self.select("TVKO"))
        self.assertNotIn("VTEXT", self.select("TVKO"))
        self.assertNotIn("/SCWM/T300", self.sent)
        self.assertEqual(snap["data"]["T001"]["omitted"], ["XPROD"])
        self.assertEqual(snap["data"]["T001"]["rows"][0]["XPROD"], "")
        self.assertTrue(snap["data"]["/SCWM/T300"]["skipped"])
        self.assertEqual(snap["data"]["TKA01"]["rows"], [])
        self.assertFalse(snap["data"]["TKA01"].get("skipped"))
        records = Application.report(snap, "core")
        self.assertEqual(records["TVKO"]["state"], "adapted")
        self.assertEqual(records["/SCWM/T300"]["state"], "skipped")
        self.assertEqual(estimates(snap)[0]["adapted"], 2)
        self.assertEqual(estimates(snap)[0]["errors"], 0)
        self.assertTrue(estimates(snap)[0]["complete"])
        self.sap.schema["T001"].add("XPROD")
        self.assertIsNone(self.update()["data"]["T001"]["changes"])

    def test_scope_keys_and_filters_never_silently_removed(self):
        self.sap.schema["T001W"].remove("WERKS")
        self.sap.schema["CSKS"].remove("DATAB")
        self.sap.schema["T000"].remove("LOGSYS")
        self.sap.schema["T001K"].remove("MANDT")
        snap=self.update()
        failed={"T001W","CSKS","/SCWM/TMAPSTLOC","T001K"}
        self.assertEqual(set(snap["history"][0]["errors"]),failed)
        self.assertFalse(failed & self.sent)
        self.sap.schema["TADIR"].remove("DELFLAG")
        self.sap.schema["TADIR"].discard("PGMID")
        custom=self.update("custom")
        self.assertNotIn("TADIR", self.sent)
        self.assertIn("DELFLAG", custom["data"]["TADIR"]["error"])
        self.assertIn("PGMID", required_fields(BY_TABLE["TADIR"]))

    def test_essential_company_fails_before_sql_and_preserves_previous(self):
        old = self.update()
        self.sap.schema["T001"].remove("BUKRS")
        with self.assertRaisesRegex(Failure,"BUKRS"):
            self.update()
        self.assertNotIn("T001", self.sent)
        self.assertEqual(load(self.cfg,self.local)["id"],old["id"])

    def test_permissions_are_not_reported_as_unsupported(self):
        self.sap.blocked.update(("CVERS","DD03L","T001W"))
        snap=self.update()
        self.assertEqual(snap["system"]["family"],"unknown")
        self.assertIn("CVERS",snap["system"]["notice"])
        self.assertIn("DD03L",snap["history"][0]["dictionary"])
        self.assertEqual(snap["history"][0]["errors"],["T001W"])
        self.assertFalse(snap["history"][0]["skipped"])
        self.assertTrue(self.select("T001").startswith("SELECT MANDT, BUKRS,"))

    def test_unknown_product_still_checks_dictionary(self):
        self.sap.components = {"SAP_BASIS":"750"}
        self.sap.schema["T001"].remove("TXKRS")
        snap=self.update()
        self.assertEqual(snap["system"]["family"],"unknown")
        self.assertNotIn("TXKRS", self.select("T001"))

    def test_release_change_requires_core_and_clears_old_groups(self):
        self.update()
        first=self.update("modules")
        self.sap.components={"SAP_BASIS":"757","S4CORE":"107"}
        with self.assertRaisesRegex(Failure,"先更新核心"):
            self.update("custom")
        self.assertEqual(load(self.cfg,self.local)["id"], first["id"])
        switched = self.update()
        self.assertEqual(switched["system"]["family"], "s4")
        self.assertNotIn("T881", switched["data"])
        self.assertTrue(switched["history"][0]["reset"])
        self.assertEqual(list(switched["stages"]),["core"])
        self.assertIsNone(switched["data"]["T001"]["changes"])
        self.assertEqual(switched["data"]["T005"]["time"], "")
        self.sap.blocked.add("CVERS")
        with self.assertRaisesRegex(Failure,"CVERS"):
            self.update()
        self.assertEqual(load(self.cfg,self.local)["id"], switched["id"])

    def test_legacy_snapshot_offline_no_detection(self):
        old=refresh(self.cfg,local=self.local,factory=Example)
        self.assertFalse(old["system"])
        fresh=self.update()
        self.assertIn("T881",fresh["data"])
        count=len(self.sap.calls)
        View(load(self.cfg,self.local)).overview()
        self.assertEqual(len(self.sap.calls),count)

    def test_unidentified_legacy_ledgers_cannot_mix_with_ecc(self):
        self.sap.blocked.add("CVERS")
        self.update()
        old = self.update("modules")
        self.assertEqual(old["system"]["family"], "unknown")
        self.assertTrue(old["data"]["FINSC_LEDGER"]["rows"])
        self.sap.blocked.clear()
        with self.assertRaisesRegex(Failure, "先更新核心"):
            self.update("modules")
        self.assertEqual(load(self.cfg, self.local)["id"], old["id"])
        self.assertEqual(self.sent, {"CVERS"})
        self.assertFalse(self.update()["data"]["FINSC_LEDGER"]["rows"])
        self.assertTrue(self.update("modules")["data"]["FINSC_LEDGER"]["skipped"])

    def test_incomplete_component_or_missing_table_preserves_previous(self):
        old = self.update()
        del self.sap.components["SAP_BASIS"]
        with self.assertRaisesRegex(Failure, "CVERS"):
            self.update()
        self.assertEqual(self.sent, {"CVERS"})
        self.sap.components["SAP_BASIS"] = "750"
        del self.sap.schema["T001W"]
        with self.assertRaisesRegex(Failure, "T001W"):
            self.update()
        self.assertNotIn("T001W", self.sent)
        self.assertEqual(load(self.cfg, self.local)["id"], old["id"])

    def test_text_client_required_and_missing_optional_header_skipped(self):
        self.sap.schema["TVKOT"].remove("MANDT")
        self.update()
        self.assertNotIn("JOIN", self.select("TVKO"))
        self.assertNotIn("VTEXT", self.select("TVKO"))

    def test_unsupported_adt_service_names_endpoint_without_echoing_reply(self):
        for sql, path in ((None, "discovery"), ("SELECT MANDT FROM T000", "datapreview/freestyle")):
            for status in (404, 405, 501):
                api = ADT(self.cfg)
                api.connection = Mock()
                api.connection.getresponse.return_value = response = Mock(status=status)
                response.read.return_value = b"PRIVATE_BODY"
                response.getheaders.return_value = []
                with self.assertRaisesRegex(Failure, path) as failure:
                    api._request(sql)
                self.assertNotIn("PRIVATE_BODY", str(failure.exception))

    def test_offline_command_does_not_treat_skips_as_errors(self):
        self.update()
        snap = self.update("modules")
        with patch("blueprint_query.settings", return_value=self.cfg), \
                patch("blueprint_query.load", return_value=snap), \
                patch("sys.argv", ["blueprint_query.py", "--check"]), patch("builtins.print") as output:
            self.assertEqual(main(), 0)
        self.assertIn("SAP ECC 6.0 EHP8", str(output.call_args_list))
        self.assertIn("'版本略過', 6", str(output.call_args_list))

    def test_short_dictionary_never_removes_fields(self):
        self.sap.short=2
        snap=self.update()
        self.assertIn("DD03L",snap["history"][0]["dictionary"])
        self.assertFalse(snap["history"][0]["skipped"])
        self.assertIn("TXKRS",self.select("T001"))
        self.assertGreater(sum(" FROM DD03L " in sql for sql in self.sap.calls),2)

    def test_ecc_disk_round_trip(self):
        self.update()
        self.sap.content["T882G"] = [dict(RBUKRS=str(i), RLDNR="0L") for i in range(1000,2510)]
        self.sap.schema["T882G"].remove("CURT3")
        result = self.update("modules")
        part = result["data"]["T882G"]
        self.assertIsInstance(part["rows"],DiskRows)
        self.assertEqual(part["omitted"],["CURT3"])
        self.assertNotIn("CURT3", self.select("T882G"))
        self.assertEqual(View(result).details({"table":"T882G","page":76})["total"],1510)
        self.assertEqual(self.update("modules")["data"]["T882G"]["changes"],[0,0,0])

    def test_optional_text_adjusted_missing_unit_and_category(self):
        self.sap.content.update(CSKS=[dict(KOKRS="A",KOSTL="B",DATBI="99991231")],
                                CSKT=[dict(KOKRS="A",KOSTL="B",DATBI="99991231",SPRAS="M",KTEXT="測試")],
                                CSLA=[dict(KOKRS="A",LSTAR="B",DATBI="99991231")])
        self.sap.schema["CSKT"].remove("LTEXT")
        self.sap.schema["CSLA"].difference_update(("LEINH","LATYP"))
        core = self.update()["data"]
        self.assertEqual(core["CSKS"]["rows"][0]["KTEXT"],"測試")
        self.assertEqual(core["CSKS"]["omitted"],["LTEXT"])
        self.assertNotIn("LTEXT",self.select("CSKT"))
        self.assertEqual(core["CSLA"]["omitted"],["LEINH","MSEHL","LATYP","DDTEXT"])
        self.assertFalse({"T006A","DD07L","DD07T"} & self.sent)

    def test_fallback_never_drops_contract_and_columns_remain_whitelisted(self):
        plan = Plan(product({"S4CORE":"108"}),self.sap.schema)
        for spec in ALL_SPECS:
            selected, missing=plan.project(spec)
            self.assertEqual(missing,[],spec.table)
            self.assertEqual(selected, spec)
            self.assertTrue(set(selected.source_fields) <= set(spec.fields))
        # 缺少控制邊界時不能將該表當作跨 Client 表。
        self.sap.schema["TRDIR"].add("MANDT")
        with self.assertRaisesRegex(TableFailure,"用戶端"):
            plan.project(BY_TABLE["TRDIR"])
