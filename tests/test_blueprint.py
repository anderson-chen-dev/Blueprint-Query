"""純本機回歸測試。命令：python -m unittest discover -s tests -v"""
import http.client
import json
import threading
import unittest
from dataclasses import replace
from unittest.mock import patch

from sample import EXAMPLE, Example, fixture
from blueprint_query import Application, Portal, GUIDE_ROUTES
from catalog import BY_TABLE, SPECS
from connection import ADT, Failure, TableFailure, parse_preview, settings
from query import View
from snapshot import directory, encode, exclusive, load, masked_view, refresh


def xml(columns, total=0):
    data = [f'<d:tableData xmlns:d="urn:preview"><d:totalRows>{total}</d:totalRows>']
    for field, values in columns:
        data.append(f'<d:columns><d:metadata d:name="{field}"/><d:dataSet>')
        data.extend(f"<d:data>{v}</d:data>" for v in values)
        data.append("</d:dataSet></d:columns>")
    return ("".join(data) + "</d:tableData>").encode()


class Local(unittest.TestCase):
    def setUp(self):
        temp = fixture()
        self.root = temp.__enter__()
        self.addCleanup(temp.__exit__, None, None, None)
        self.local = self.root / "local"
        self.cfg = settings(self.root)

    def acquire(self, source=Example, cfg=None):
        return refresh(cfg or self.cfg, local=self.local, factory=source)

    def configure(self, text):
        (self.root / "ADT.ini").write_text(text, encoding="utf-8-sig")
        return settings(self.root)

    def test_config(self):
        self.assertFalse(self.cfg.mask)
        self.assertTrue(self.configure(EXAMPLE.replace('false', 'true')).mask)
        self.assertEqual(self.configure(EXAMPLE.replace('EXAMPLE_ONLY', '%#;=中文')).password, '%#;=中文')
        self.assertNotIn("EXAMPLE_ONLY", repr(self.cfg))
        with patch.dict("os.environ", {"BLUEPRINT_SAP_PASSWORD": "pwd"}):
            self.assertEqual(self.configure(EXAMPLE.replace('EXAMPLE_ONLY', '')).password, 'pwd')

    def test_bad_config_does_not_disclose_credentials(self):
        for old, new in [("https://", "http://"), ("000", "1"), ("false", "random"),
                         ("100", "-1"), ("ZF", "X'"), ("example.invalid", "x:y@invalid"),
                         ("2026-12-15", "2026-13-99"), ("password =", "broken")]:
            with self.subTest(key=old):
                with self.assertRaises(Failure) as exc:
                    self.configure(EXAMPLE.replace(old, new))
                self.assertNotIn("EXAMPLE_ONLY", str(exc.exception))

    def test_only_preview_xml_without_dtd_is_accepted(self):
        preview = xml([("A", ["測試"])]).decode()
        for encoding in ("utf-8", "utf-16"):
            with self.subTest(encoding=encoding):
                self.assertEqual(parse_preview(preview.encode(encoding), ["A"])[0], [{"A":"測試"}])
                with self.assertRaisesRegex(TableFailure, "資料預覽格式不符"):
                    parse_preview(("<!DOCTYPE tableData>" + preview).encode(encoding), ["A"])

    def test_catalog(self):
        self.assertEqual(len(SPECS), len(BY_TABLE))
        for spec in SPECS:
            sql = spec.sql(self.cfg)
            self.assertLessEqual(len(sql), 255)
            self.assertTrue(sql.startswith('SELECT '))
            self.assertFalse('*' in sql or ';' in sql)
            self.assertTrue(set(spec.keys) <= set(spec.fields))
            self.assertIn(" ORDER BY ", sql)
            if spec.dated:
                self.assertIn("DATAB <= '20261215' AND DATBI >= '20261215'", sql)
        self.assertIn("WHERE MANDT = '000'", BY_TABLE["T000"].sql(self.cfg))
        self.assertIn("SPRAS = 'M'", BY_TABLE["TVKO"].sql(self.cfg))

    def test_preview_alignment_and_special_values(self):
        raw = xml([("B", ["&amp;", "", "中文"]), ("A", ["0001", "0002", "0003"])])
        rows, _ = parse_preview(raw, ["A", "B"])
        self.assertEqual(rows, [{"A":"0001","B":"&"}, {"A":"0002","B":""}, {"A":"0003","B":"中文"}])
        self.assertEqual(parse_preview(xml([("A", [])]), ["A"]), ([], 0))
        for raw in (b"<html/>", b"<oops", xml([("B", []),("B", [])]), xml([("A", [])]),
                    xml([("A", ["a"]),("B", [])]), b"<!DOCTYPE test><test/>"):
            with self.assertRaises(TableFailure):
                parse_preview(raw, ["A","B"])

    def test_client_and_truncation(self):
        api = ADT(replace(self.cfg, limit=2))
        spec = BY_TABLE["FAGL_SEGM"]
        for n, total, cut in [(1,1,False), (2,2,False), (2,3,True), (2,4,True)]:
            api._request = lambda sql,size: (xml([("NROWS",[total])]) if "COUNT(" in sql else
                                              xml([("MANDT", ["000"]*n), ("SEGMENT", range(n))], 0))
            rows, capped = api.read(spec)
            self.assertEqual(capped,cut)
            self.assertEqual(len(rows), min(2,n))
            self.assertNotIn('MANDT',rows[0])
        api._request = lambda sql,size: (xml([("NROWS",[1])]) if "COUNT(" in sql else
                                         xml([("MANDT", ["123"]), ("SEGMENT", ["X"])]))
        with self.assertRaises(Failure):
            api.read(spec)

    def test_offline_restart_and_consistency(self):
        first = self.acquire()
        self.assertEqual(load(self.cfg,self.local),first)
        self.assertFalse(first["history"][0]["errors"])
        self.assertNotIn(self.cfg.password,encode(first).decode())
        def forbidden(*_):
            self.fail("an existing snapshot must not contact SAP")
        app = Application(self.root,self.local,forbidden)
        app.init()
        self.assertFalse(app.status()["busy"])
        self.assertEqual(app.query("/api/overview",{})["info"]["id"],first["id"])
        for field,value in [("client","999"),("url","https://else.invalid"),
                            ("user","different"),("mask",True),("language","EN")]:
            self.assertIsNone(load(replace(self.cfg, **{field:value}),self.local))
        self.assertEqual(load(replace(self.cfg,password="changed"),self.local), first)

    def test_filter_and_paging(self):
        view = View(self.acquire())
        self.assertIn('T001',view.search({"q":"bukrs"}))
        self.assertIn("TVKO",view.search({"q":"TVKOT"}))
        self.assertEqual(view.search({"q":"T001W 示範工廠 12"})["T001W"]["count"],1)
        self.assertEqual(view.search({"q":"unmatched"}),{})
        d = view.details({"table":"T001","sort":"BUKRS","desc":True,"page":2,"size":20})
        self.assertEqual(len(d["rows"]),6)
        self.assertEqual(d["rows"][0]["BUKRS"],"1005")
        # 關鍵字可跨欄位，02 也會命中公司代碼 1022 和 1025。
        self.assertEqual(view.details({"table":"T001","q":"物流 02"})["total"],3)
        self.assertEqual(view.details({"table":"T001","q":"物流 1001"})["total"],1)
        for args in ({"table":"T001;DROP"}, {"table":"T001","size":0}, {"table":"T001","sort":"secret"}):
            with self.assertRaises(Failure):
                view.details(args)

    def test_organization_junction_and_mask(self):
        snap=self.acquire()
        hidden = masked_view(self.cfg, snap, self.local)
        self.assertNotIn("範例製造",encode(hidden).decode())
        self.assertEqual(hidden["client"],"•••")
        self.assertEqual(snap["client"],"000")
        for source in (snap,hidden):
            view=View(source)
            company=view.rows("T001")[0]["BUKRS"]
            self.assertEqual(len(view.related(company)["T001W"]),3)
            self.assertEqual(len(view.related(company)["TVTA"]),5)
            self.assertEqual(view.organization({"company":company})["slot"],0)
        self.assertEqual([r["WERKS"] for r in View(snap).related("1000")["T001W"]],["P000","P026","P052"])

    def test_hard_mask_and_temporary_mask(self):
        first = self.acquire()
        app = Application(self.root,self.local)
        state = dict(id=first["id"],slot=0,mask=True)
        name = app.query("/api/overview",state)["company"]
        self.assertNotEqual(name,"1000")
        hidden = self.acquire(cfg=self.configure(EXAMPLE.replace("false","true")))
        self.assertNotIn("範例製造",encode(hidden).decode())
        self.assertEqual(hidden["data"]["T001"]["rows"][0]["BUKRS"],name)
        result=app.query("/api/details",dict(id=hidden["id"],mask=False,table="T001"))
        self.assertEqual(result["rows"][0]["BUKRS"],name)
        with self.assertRaises(Failure):
            app.query("/api/details",dict(id=first["id"],table="T001"))
        self.assertEqual(load(self.cfg,self.local),first)

    def test_prior_snapshot_survives_interruption(self):
        class Denied(Example):
            def read(self, spec):
                if spec.table=="T001K":
                    raise TableFailure("restricted")
                return super().read(spec)
        class Dropped(Example):
            def read(self,spec):
                raise Failure("network")
        first=self.acquire()
        for source in (Denied, Dropped):
            with self.assertRaises(Failure):
                self.acquire(source)
            self.assertEqual(load(self.cfg,self.local),first)
        with patch("snapshot.os.replace",side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.acquire()
        self.assertEqual(load(self.cfg,self.local),first)
        with exclusive(self.local):
            with self.assertRaises(Failure):
                self.acquire()

    def test_changes(self):
        class Changed(Example):
            def read(self, spec):
                rows, cut=super().read(spec)
                if spec.table=="T001":
                    rows[0]["WAERS"]="JPY"
                    rows[1]["BUKRS"]="ZZZZ"
                return rows,cut
        first=self.acquire()
        second=self.acquire(Changed)
        self.assertEqual(second["data"]["T001"]["changes"],[1,1,1])
        self.assertIsNone(second["data"]["T001L"]["changes"])
        self.assertEqual(len(second["history"]),2)
        self.assertEqual(json.loads((directory(self.cfg,self.local)/"previous.json").read_bytes()),first)
        third=self.acquire(cfg=replace(self.cfg,key_date="2026-12-16"))
        self.assertIsNone(third["data"]["CSKS"]["changes"])

    def test_connection_guide_only_serves_bundled_images(self):
        app = Application(self.root, self.local)
        before = (self.root / "ADT.ini").read_bytes()
        with Portal(0, app) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def image(url, headers=None):
                conn = http.client.HTTPConnection(server.address, timeout=5)
                try:
                    conn.request("GET", url, headers=headers or {})
                    r = conn.getresponse()
                    return r.status, r.getheader("Content-Type"), r.read()
                finally:
                    conn.close()

            try:
                self.assertEqual(len(GUIDE_ROUTES), 3)
                for url, path in GUIDE_ROUTES.items():
                    self.assertEqual(image(url), (200, "image/png", path.read_bytes()))
                    self.assertEqual(image(url, {"Host":"unknown"})[0], 403)
                for url in ("/connection-guide/", "/connection-guide/ADT.ini",
                            "/connection-guide/../ADT.ini", "/connection-guide/%2e%2e/ADT.ini",
                            "/docs/assets/sicf-adt.png", "/connection-guide/plants-en.gif"):
                    self.assertEqual(image(url)[0], 404)
                with patch.dict(GUIDE_ROUTES, {url: self.root / "missing.png" for url in GUIDE_ROUTES}):
                    self.assertEqual(image(next(iter(GUIDE_ROUTES)))[0], 404)
            finally:
                server.shutdown()
                thread.join(timeout=5)
        self.assertEqual((self.root / "ADT.ini").read_bytes(), before)

    def test_http_boundary(self):
        self.acquire()
        app=Application(self.root,self.local)
        with Portal(0,app) as server:
            th=threading.Thread(target=server.serve_forever, daemon=True)
            th.start()
            def request(method,path,headers=None,payload=None):
                conn=http.client.HTTPConnection(server.address,timeout=5)
                conn.request(method,path,json.dumps(payload or {}).encode(),headers or {})
                r=conn.getresponse()
                body=r.read()
                conn.close()
                return r.status,body
            try:
                for path in ("/", "/links.js", "/map.js", "/map.css", "/app.js", "/style.css"):
                    self.assertEqual(request("GET",path)[0],200)
                for path in ("/ADT.ini","/local/trust.json","/../ADT.ini","/api/refresh"):
                    self.assertEqual(request("GET",path)[0],404)
                self.assertEqual(request("GET","/",{"Host":"unknown"})[0],403)
                h={"Content-Type":"application/json","Origin":"http://"+server.address,"X-Blueprint":app.token}
                for k in h:
                    self.assertEqual(request("POST","/api/refresh",{**h,k:"invalid"})[0],403)
                for value in (None,False,1,"true"):
                    payload={"stage":"modules"}
                    if value is not None:
                        payload["confirmed"]=value
                    with patch.object(app,"start") as start:
                        self.assertEqual(request("POST","/api/refresh",h,payload)[0],422)
                        start.assert_not_called()
                for stage in (None, "", "invalid", "bulk"):
                    self.assertEqual(request("POST","/api/refresh",h,{"stage":stage,"confirmed":True})[0],422)
                with patch.object(app,"start",return_value=True) as start:
                    self.assertEqual(request("POST","/api/refresh",h,{"stage":"modules","confirmed":True})[0],202)
                    start.assert_called_once_with("modules")
                status,payload=request("POST","/api/overview",h)
                self.assertEqual(status,200)
                self.assertNotIn(self.cfg.password.encode(),payload)
                self.assertNotIn(self.cfg.url.encode(),payload)
                self.assertFalse(app.status()["busy"])
            finally:
                server.shutdown()
                th.join(3)


if __name__=="__main__":
    unittest.main()
