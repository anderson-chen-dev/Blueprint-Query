"""本機合成快照及 HTTPS ADT。確認前禁止連線，確認後只讀指定物件。"""
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from sample import EXAMPLE, Example, fixture
from blueprint_query import Application
from connection import ADT, Failure, settings, source_path_for
from snapshot import refresh
from test_tls_handshake import Discovery, generate_cert, loopback


class Objects(Example):
    def read(self, spec):
        if spec.module != "AB":
            return super().read(spec)
        objects = {
            "ENHHEADER": [dict(ENHNAME="ZDEMO", VERSION="A")],
            "BADI_IMPL": [dict(BADI_NAME="ZDEMO_TEST", ENHNAME="ZDEMO", POS=str(i),
                               BADI_IMPL=f"ZDEMO_{i}", CLASS_NAME=f"ZCL_TEST_{i}") for i in (1, 2)],
        }
        return [{f: row.get(f, "") for f in spec.fields} for row in objects.get(spec.table, [])], False


class SourceReader(unittest.TestCase):
    def test_resource_paths(self):
        for kind, name, path in (
                ("class", "ZCL_REPORT", "oo/classes/zcl_report"),
                ("program", "ZREPORT", "programs/programs/zreport"),
                ("include", "ZREPORT===E", "programs/includes/zreport%3D%3D%3De"),
                ("function", "/NS/TEST", "functions/groups/%2Fns%2Fgroup/fmodules/%2Fns%2Ftest"),
                ("interface", "YIF_REPORT", "oo/interfaces/yif_report")):
            self.assertEqual(source_path_for(dict(kind=kind,name=name,group="/NS/GROUP")),path+"/source/main")
        for name in ["", "Z/F", "Z../test", "Z?other=x", "Z\n", "Z/test/x/y", "Z" * 99]:
            with self.assertRaises(Failure):
                source_path_for(dict(kind="include",name=name))

    def test_reject_non_source(self):
        with fixture() as folder:
            adt = ADT(settings(folder))
            for body in (b"", b"\x00", b"\xff", b" <html>PRIVATE", b"<!DOCTYPE html>PRIVATE", b"<?xml PRIVATE"):
                with patch.object(adt, "_request", return_value=body), self.assertRaises(Failure) as exc:
                    adt.read_source({})
                self.assertNotIn("PRIVATE", str(exc.exception))
            with patch.object(adt, "_request",return_value=b"\xef\xbb\xbf<fs>-abc = '1'."):
                self.assertEqual(adt.read_source({}), "<fs>-abc = '1'.")

    def test_only_selected_object_after_confirmation(self):
        get_discovery = Discovery.do_GET
        replies = [(200,"text/plain; charset=utf-8","* 測試 <tag>"),(200,"text/plain","* 更新後"),
                   (403,"text/plain","PRIVATE"),(404,"text/plain","PRIVATE"),(302,"text/html","PRIVATE"),
                   (200,"text/html","PRIVATE")]
        received = []

        def get(handler):
            url = urlsplit(handler.path)
            if url.path.endswith("/discovery"):
                return get_discovery(handler)
            received.append((url.path, parse_qs(url.query), handler.headers["Accept"]))
            status, mime, text = replies[len(received)-1]
            body = text.encode()
            handler.send_response(status)
            handler.send_header("Content-Type",mime)
            handler.send_header("Content-Length",str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)

        with fixture() as root, patch.object(Discovery,"do_GET",get):
            ctx, pin = generate_cert(root)
            with loopback(ctx) as srv:
                ini = EXAMPLE.replace("https://example.invalid",srv.url).replace(
                    "language = ZF", f"language = ZF\nexpired_cert_sha256 = {pin}")
                (root / "ADT.ini").write_text(ini, encoding="utf8")
                local = root / "local"
                cfg = settings(root)
                for stage in ("core","custom"):
                    snap = refresh(cfg, local=local, factory=Objects, stage=stage)
                app = Application(root,local)
                fields = dict(id=snap["id"],table="ENHHEADER",mask=False)
                row = app.query("/api/details",fields)
                self.assertNotIn("sources", app.query("/api/details",{**fields,"mask":True}))
                self.assertEqual(len(row["sources"][0]),2)
                target = next(t for t in row["sources"][0] if t["name"]=="ZCL_TEST_2")
                args = dict(**fields, confirmed=True, keys=["ZDEMO","A"], target=target)
                for override in ({"confirmed":False},{"confirmed":1},{"mask":True},{"mask":None},
                                 {"table":"T001"},{"keys":["ZOTHER","A"]},{"id":"stale"},
                                 {"target":dict(target, name="ZOTHER")},{"target":dict(target,kind="program")}):
                    with self.assertRaises(Failure):
                        app.query("/api/source", {**args,**override})
                self.assertEqual((srv.calls,received),([],[]))
                before = {p:p.read_bytes() for p in local.rglob("*") if p.is_file()}
                for status, mime, text in replies:
                    if status==200 and mime.startswith("text/plain"):
                        self.assertEqual(app.query("/api/source",args)["source"],text)
                    else:
                        with self.assertRaises(Failure) as exc:
                            app.query("/api/source",args)
                        self.assertNotIn("PRIVATE",str(exc.exception))
                self.assertEqual(received,[("/sap/bc/adt/oo/classes/zcl_test_2/source/main",
                                         {"version":["active"],"sap-client":["000"],"sap-language":["ZF"]},
                                         "text/plain")]*len(replies))
                self.assertEqual(before, {p:p.read_bytes() for p in local.rglob("*") if p.is_file()})
