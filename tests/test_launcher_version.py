"""用模擬的本機入口驗證更新、重試及換環境，不使用真實連線設定。"""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import blueprint_query as bq


class LauncherVersion(unittest.TestCase):
    def test_build_is_frozen_and_only_covers_application_files(self):
        original = bq.BUILD
        restore = Path.read_bytes
        paths = []

        def changed(path):
            paths.append(path.relative_to(bq.ROOT).as_posix())
            return b"updated" if path.name == "connection.py" else restore(path)

        with patch.object(Path, "read_bytes", changed):
            self.assertNotEqual(bq.build_digest(bq.ROOT), original)
        self.assertEqual(bq.BUILD, original)
        self.assertIn("web/app.js", paths)
        self.assertTrue(all(path.startswith("web/") or path.endswith(".py") for path in paths))

    def test_health_requires_same_install_build_scope_and_version(self):
        valid = {"Server": "BlueprintQuery/" + bq.VERSION + " ",
                 "X-Blueprint-Install": bq.digest(str(bq.ROOT.resolve())),
                 "X-Blueprint-Build": bq.BUILD, "X-Blueprint-Reuse": "1"}
        with patch.object(bq.http.client, "HTTPConnection") as http:
            response = http.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({"app": "Blueprint Query", "version": 1}).encode()
            for key, value in (("Server", "BlueprintQuery/1.3"), ("X-Blueprint-Install", "elsewhere"),
                               ("X-Blueprint-Install", None), ("X-Blueprint-Build", None),
                               ("X-Blueprint-Build", "old"), ("X-Blueprint-Reuse", "0")):
                with self.subTest(key=key, value=value):
                    response.getheader.side_effect = {**valid, key: value}.get
                    self.assertEqual(bq.running_version(8876), "other")
            response.getheader.side_effect = valid.get
            self.assertEqual(bq.running_version(8876), bq.VERSION)
            response.read.return_value = b'{"app":"other service"}'
            self.assertIsNone(bq.running_version(8876))

    def test_changed_profile_failure_and_missing_cache_prevent_reuse(self):
        app = bq.Application()
        configured = MagicMock()
        configured.stat.return_value.st_mtime_ns = 1
        with patch.object(bq, "settings") as settings, patch.object(bq, "marker", return_value=configured) as marker, \
                patch.object(bq, "source_path") as path, patch.object(app, "current") as current:
            current.return_value = (settings.return_value, SimpleNamespace(snap={"id": "example"}))
            app.init()
            path.return_value.is_file.return_value = True
            self.assertTrue(app.reusable())
            settings.assert_called_with(app.root, local_only=True)
            path.return_value.is_file.return_value = False
            self.assertFalse(app.reusable())
            app.update(busy=True)
            self.assertTrue(app.reusable())
            app.update(busy=False, error="HTTPS 驗證失敗")
            path.return_value.is_file.return_value = True
            self.assertFalse(app.reusable())
            app.update(error="")
            configured.stat.return_value.st_mtime_ns = 2
            self.assertFalse(app.reusable())
            marker.return_value = MagicMock()
            marker.return_value.stat.return_value.st_mtime_ns = 1
            self.assertFalse(app.reusable())
            settings.side_effect = bq.Failure("設定無法讀取")
            self.assertFalse(app.reusable())

    def test_version_visible_even_on_failed_configuration(self):
        app = bq.Application()
        with patch.object(app, "current") as current:
            cfg = SimpleNamespace(mask=False, shared=False, limit=0, key_date="2026-12-16",
                                  verify_tls=False, encrypted=True)
            current.return_value = (cfg, bq.View(None))
            self.assertEqual(app.query("/api/overview", {})["version"], bq.VERSION)
            current.side_effect = bq.Failure("設定無法讀取")
            self.assertEqual(app.query("/api/overview", {})["version"], bq.VERSION)

    def test_launcher_reuses_only_healthy_instance_and_setup_forces_new_port(self):
        for version, setup, start_new in (("other", False, True), ("1.3", False, True),
                                          (bq.VERSION, False, False), (bq.VERSION, True, True)):
            argv = ["blueprint_query.py", "--launcher"] + (["--setup"] if setup else [])
            with self.subTest(version=version, setup=setup), patch.object(bq.sys, "argv", argv), \
                    patch.object(bq, "configure", return_value=True), patch.object(bq, "Application") as app, \
                    patch.object(bq, "Portal", side_effect=[OSError(), MagicMock()]) as portal, \
                    patch.object(bq, "running_version", return_value=version), \
                    patch.object(bq.webbrowser, "open") as browser, patch("builtins.print"):
                self.assertEqual(bq.main(), 0)
                self.assertEqual(portal.call_count, 1 + int(start_new))
                self.assertEqual(app.return_value.init.call_count, int(start_new))
                browser.assert_called_once_with(f"http://127.0.0.1:{bq.PORT + int(start_new)}/")

    def test_foreign_service_and_exhausted_ports_are_not_reused(self):
        for result, port in ((None, "8876"), ("other", "65535")):
            with self.subTest(result=result), patch.object(bq.sys, "argv", ["blueprint_query.py", "--port", port]), \
                    patch.object(bq, "Portal", side_effect=OSError()), patch.object(bq, "running_version", return_value=result), \
                    patch.object(bq.webbrowser, "open") as browser, self.assertRaises(bq.Failure):
                bq.main()
            browser.assert_not_called()
