"""以合成物件目錄核對本機程式碼候選，不連線 SAP。"""
from pathlib import Path
from uuid import uuid4
import unittest
from unittest.mock import patch

from catalog import BY_TABLE
from query import View
from source_targets import SOURCE_TABLES, targets
from storage import DiskRows, Writer


def catalog(**tables):
    data = {}
    for table, items in tables.items():
        rows = items if isinstance(items, DiskRows) else [
            {**dict.fromkeys(BY_TABLE[table].fields, ""), "VERSION": "A", **item} for item in items]
        data[table] = dict(rows=rows, time="2026-12-16", cut=False, error="", changes=None)
    return View(dict(masked=False, data=data))


def names(view, table, **row):
    return [(t["kind"], t["name"], t["group"]) for t in targets(view, table, row)]


class SourceTargets(unittest.TestCase):
    def test_unsupported_and_masked(self):
        self.assertTrue(all(BY_TABLE[t].module == "AB" for t in SOURCE_TABLES))
        view = catalog()
        self.assertEqual(names(view, "T001", NAME="ZDEMO"), [])
        self.assertEqual(names(view, "TADIR", OBJECT="TABL", OBJ_NAME="ZDEMO"), [])
        self.assertEqual(names(view, "TSTC", TCODE="ZPARAM", PGMNA="SAPMSSY0"), [])
        self.assertEqual(names(view, "TRDIR", NAME="ZDEMO/OTHER"), [])
        self.assertEqual(names(view, "TRDIR", NAME="ZDEMO", SUBC="1"),
                         [("program", "ZDEMO", "")])
        view.snap["masked"] = True
        self.assertEqual(names(view, "TRDIR", NAME="ZDEMO", SUBC="1"), [])

    def test_program_include_transaction_and_repository_type(self):
        view = catalog(TRDIR=[dict(NAME="YREPORT", SUBC="1"), dict(NAME="ZPART", SUBC="I")],
                       TSTC=[dict(TCODE="ZSHOW", PGMNA="YREPORT")])
        for table, row in (("TSTC", {"PGMNA": "YREPORT"}), ("TSTCT", {"TCODE": "ZSHOW"}),
                           ("TADIR", {"OBJECT": "TRAN", "OBJ_NAME": "ZSHOW"})):
            self.assertEqual(names(view, table, **row), [("program", "YREPORT", "")])
        for table, row in (("TRDIRT", {"NAME": "ZPART"}), ("TRDIR", {"NAME": "ZPART", "SUBC": "I"}),
                           ("TADIR", {"OBJECT": "PROG", "OBJ_NAME": "ZPART"}),
                           ("D010INC", {"MASTER": "YREPORT", "INCLUDE": "ZPART"})):
            self.assertEqual(names(view, table, **row), [("include", "ZPART", "")])
        for obj, expected in (("CLAS", "class"), ("INTF", "interface")):
            self.assertEqual(names(view, "TADIR", OBJECT=obj, OBJ_NAME="/DEMO/TEST"),
                             [(expected, "/DEMO/TEST", "")])

    def test_function_group_and_group_from_tfdir(self):
        view = catalog(ENLFDIR=[dict(FUNCNAME="ZRUN", AREA="ZAPP")],
                       TFDIR=[dict(FUNCNAME="ZRUN", PNAME="SAPLZAPP", INCLUDE="01"),
                              dict(FUNCNAME="ZREAD", PNAME="SAPLZAPP", INCLUDE="02")],
                       TBE34=[dict(PRDKT="TEST", FUNCT="ZRUN")],
                       TPS34=[dict(PRDKT="TEST", FUNCT="ZREAD")])
        expected = [("function", "ZRUN", "ZAPP"), ("function", "ZREAD", "ZAPP")]
        self.assertEqual(names(view, "TADIR", OBJECT="FUGR", OBJ_NAME="ZAPP"), expected)
        self.assertEqual(names(view, "TBE24", PRDKT="TEST"), expected)
        self.assertEqual(names(view, "TFDIR", FUNCNAME="ZRUN", INCLUDE="01"), expected[:1])
        self.assertEqual(names(view, "TFDIR", FUNCNAME="/DEMO/RUN", PNAME="/DEMO/SAPLAPP"),
                         [("function", "/DEMO/RUN", "/DEMO/APP")])
        self.assertEqual(names(view, "TFDIR", FUNCNAME="ZUNKNOWN", INCLUDE="02"), [])
        self.assertEqual(names(view, "MODSAP", MEMBER="EXIT_SAP_TEST_001"), [])

    def test_enhancement_uses_implementation_and_never_host(self):
        view = catalog(BADI_IMPL=[
            dict(ENHNAME="ZIMPL", BADI_NAME="TEST", BADI_IMPL="ZA", CLASS_NAME="ZCL_A"),
            dict(ENHNAME="ZIMPL", BADI_NAME="TEST", BADI_IMPL="ZB", CLASS_NAME="/DEMO/CL_B"),
            dict(ENHNAME="ZOTHER", BADI_NAME="TEST", BADI_IMPL="ZA", CLASS_NAME="ZCL_OTHER")],
            ENHINCINX=[
                dict(ENHNAME="ZIMPL", PROGRAMNAME="SAPMAIN", ENHINCLUDE="POOL=====E001"),
                dict(ENHNAME="ZIMPL", PROGRAMNAME="SAPMAIN", ENHINCLUDE="POOL=====E001"),
                dict(ENHNAME="ZIMPL", VERSION="I", ENHINCLUDE="ZINACTIVE"),
                dict(ENHNAME="ZEMPTY", PROGRAMNAME="ZHOST")])
        expected = [("class", "ZCL_A", ""), ("class", "/DEMO/CL_B", ""), ("include", "POOL=====E001", "")]
        self.assertEqual(names(view, "ENHHEADER", ENHNAME="ZIMPL"), expected)
        self.assertEqual(names(view, "ENHOBJ", ENHNAME="ZIMPL", MAIN_NAME="ZHOST"), expected)
        self.assertEqual(names(view, "BADIIMPL_ENH", ENHNAME="ZIMPL", BADI_NAME="TEST", BADI_IMPL="ZB"),
                         expected[1:2])
        self.assertEqual(names(view, "ENHOBJ", ENHNAME="ZEMPTY", OBJ_NAME="ZHOST"), [])
        self.assertEqual(names(view, "ENHINCINX", ENHNAME="STANDARD", ENHINCLUDE="POOL=====E001"), [])
        self.assertEqual(names(view, "ENHINCINX", ENHNAME="ZIMPL", ENHINCLUDE="ZHOST", PROGRAMNAME="ZHOST"), [])
        for candidate in targets(view, "ENHHEADER", {"ENHNAME": "ZIMPL"}):
            self.assertEqual(set(candidate), {"kind", "name", "group", "via"})
            self.assertTrue(candidate["via"])

    def test_classic_badi_and_cmod_follow_bound_implementation_only(self):
        view = catalog(SXC_CLASS=[dict(IMP_NAME="ZIMP", INTER_NAME="IF_ONE", IMP_CLASS="ZCL_ONE"),
                                  dict(IMP_NAME="ZIMP", INTER_NAME="IF_TWO", IMP_CLASS="ZCL_TWO")],
                       SXC_EXIT=[dict(IMP_NAME="ZIMP", EXIT_NAME="EXIT")],
                       SXC_ATTR=[dict(IMP_NAME="ZIMP", MIG_ENHNAME="ZMIG")],
                       MODACT=[dict(NAME="YPROJECT", BADI_IMP="ZIMP", MEMBER="EXIT")])
        expected = [("class", "ZCL_ONE", ""), ("class", "ZCL_TWO", "")]
        self.assertEqual(names(view, "SXC_ATTR", IMP_NAME="ZIMP"), expected)
        self.assertEqual(names(view, "SXS_INTER", EXIT_NAME="EXIT", INTER_NAME="IF_ONE"), expected[:1])
        self.assertEqual(names(view, "ENHHEADER", ENHNAME="ZMIG"), expected)
        self.assertEqual(names(view, "MODATTR", NAME="YPROJECT"), expected)

    def test_composite_and_spot_follow_unique_children_with_cycles(self):
        view = catalog(ENHCOMPCHILDCOMP=[dict(ENHCOMPOSITE="ZC1", CHILDCOMPOSITE="ZC2"),
                                        dict(ENHCOMPOSITE="ZC2", CHILDCOMPOSITE="ZC1")],
                       ENHCOMPCHILDENH=[dict(ENHCOMPOSITE="ZC2", CHILDENH="ZIMPL")],
                       ENHSPOTCOMPSPOT=[dict(ENHSPOTCOMPOSITE="ZSC", CHILDSPOT="ZSPOT")],
                       BADI_SPOT=[dict(ENHSPOTNAME="ZSPOT", BADI_NAME="DEMO")],
                       BADI_IMPL=[dict(BADI_NAME="DEMO", ENHNAME="ZIMPL", CLASS_NAME="ZCL_IMPL")])
        expected = [("class", "ZCL_IMPL", "")]
        self.assertEqual(names(view, "ENHCOMPHEADER", ENHCOMPOSITE="ZC1"), expected)
        self.assertEqual(names(view, "ENHSPOTCOMPHEAD", ENHSPOTCOMPOSITE="ZSC"), expected)
        self.assertEqual(names(view, "TADIR", OBJECT="ENHC", OBJ_NAME="ZC1"), expected)

    def test_sqlite_uses_indexed_positions_without_full_iteration(self):
        spec = BY_TABLE["BADI_IMPL"]
        rows = [{**dict.fromkeys(spec.fields, ""), "BADI_NAME": "TEST", "POS": str(i),
                 "ENHNAME": f"ZIMP{i}", "CLASS_NAME": f"ZCLASS{i}"} for i in range(1510)]
        root = Path(__file__).resolve().parents[1] / ".work" / uuid4().hex
        root.mkdir(parents=True)
        self.addCleanup(root.rmdir)
        with Writer(root, "0123456789abcdef") as writer:
            part = {"rows": rows}
            writer.store(spec, part, None, True, None)
            self.addCleanup((root / "tables").rmdir)
            writer.finish()
            view = catalog(BADI_IMPL=part["rows"])
            with patch.object(DiskRows, "__iter__", side_effect=AssertionError("不可逐行掃描")):
                self.assertEqual(names(view, "ENHHEADER", ENHNAME="ZIMP1500"),
                                 [("class", "ZCLASS1500", "")])
