"""以一次性自簽憑證和本機 ADT 替身重現 HTTPS 代碼 18。"""
import base64
import hashlib
import io
import json
import os
import shutil
import socket
import ssl
import subprocess
import threading
import unittest
from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from sample import EXAMPLE, fixture
from connection import ADT, Failure, digest, settings
from first_run import configure, marker
from repair_tls import repair


def generate_cert(folder):
    # Git for Windows 內附原生 Windows 版 OpenSSL，可在沒有 MSYS 終端時使用。
    git_bin = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/mingw64/bin"
    openssl = shutil.which("openssl", path=str(git_bin)) or shutil.which("openssl")
    if not openssl:
        raise unittest.SkipTest("這組本機 TLS 測試需要 OpenSSL 命令列工具產生暫時憑證。")
    subprocess.run([
        openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
        "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
        "-keyout", "key.pem", "-out", "cert.pem",
    ], cwd=folder, check=True, timeout=20, capture_output=True)
    cert = folder / "cert.pem"
    pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text("ascii"))).hexdigest()
    return server_context(cert), pin


def server_context(cert):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, cert.with_name("key.pem"))
    return context


class Discovery(BaseHTTPRequestHandler):
    def do_GET(self):
        # 僅記錄有無驗證標頭，避免留存任何登入內容。
        self.server.calls.append((urlsplit(self.path).path, bool(self.headers.get("Authorization"))))
        self.send_response(200)
        self.send_header("X-CSRF-Token", "test-only-token")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_):
        pass


@contextmanager
def loopback(context):
    with HTTPServer(("127.0.0.1", 0), Discovery) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        server.calls = []
        server.url = f"https://127.0.0.1:{server.server_port}"
        worker = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join(timeout=3)


class TLSHandshake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        tmp = stack.enter_context(fixture())
        _, cls.pin = generate_cert(tmp)
        cls.cert = tmp / "cert.pem"

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = stack.enter_context(fixture())
        self.trust = self.root / "local" / "trust.json"
        self.trust.parent.mkdir()
        self.context = server_context(self.cert)
        self.server = stack.enter_context(loopback(self.context))
        self.configure(self.server.url)

    def configure(self, url, ca=""):
        ini = EXAMPLE.replace("https://example.invalid", url)
        ini = ini.replace("language = ZF", f"language = ZF\ntimeout = 3\nca_file = {ca}")
        (self.root / "ADT.ini").write_text(ini, encoding="utf-8")
        return settings(self.root)

    def assert_private(self, cfg, output):
        login = base64.b64encode(f"{cfg.user}:{cfg.password}".encode()).decode("ascii")
        for private in (cfg.user, cfg.password, login, "test-only-token"):
            self.assertNotIn(private, output)

    def rejected(self, cfg, server):
        log = io.StringIO()
        with redirect_stdout(log), redirect_stderr(log), self.assertRaises(Failure) as caught:
            with ADT(cfg):
                self.fail("未受信任的伺服器不應完成登入")
        self.assertEqual(server.calls, [])
        self.assert_private(cfg, log.getvalue() + str(caught.exception))
        return str(caught.exception)

    def test_untrusted_self_signed_is_code_18_before_any_http(self):
        with socket.create_connection(self.server.server_address, timeout=3) as sock:
            with self.assertRaises(ssl.SSLCertVerificationError) as caught:
                with ssl.create_default_context().wrap_socket(sock, server_hostname="127.0.0.1"):
                    self.fail("本機自簽憑證不可被系統信任")
        self.assertEqual(caught.exception.verify_code, 18)
        self.assertIn("18", self.rejected(settings(self.root), self.server))
        self.assertFalse(self.trust.exists())

    def test_wrong_pin_never_sends_login(self):
        self.trust.write_text(json.dumps({digest(self.server.url): "0" * 64}), encoding="utf-8")
        self.assertIn("指紋", self.rejected(settings(self.root), self.server))

    def test_new_install_saves_without_prompt_then_connects_to_self_signed_service(self):
        from sample import ROOT
        ini = self.root / "ADT.ini"
        ini.unlink()
        (self.root / "ADT.example.ini").write_bytes((ROOT / "ADT.example.ini").read_bytes())
        def dialog(old, submit, cached):
            self.assertFalse(cached)
            self.assertEqual(old["verify_tls"], "false")
            submit(dict(base_url=self.server.url, user="SAMPLE", password="TEST_ONLY", client="000"),
                   self.fail, lambda *_: self.fail("預設不應要求核對憑證"))
            return True
        with patch("repair_tls.repair", side_effect=AssertionError("不應走指紋登記")):
            self.assertTrue(configure(self.root, self.root / "local", show=dialog))
        self.assertFalse(self.server.calls)
        cfg = settings(self.root)
        self.assertTrue(cfg.encrypted)
        self.assertFalse(cfg.verify_tls)
        with ADT(cfg) as session:
            self.assertFalse(session.pinned)
        self.assertEqual(self.server.calls, [("/sap/bc/adt/discovery", True)])
        self.assertFalse(self.trust.exists())
        self.assertEqual(ssl.create_default_context().verify_mode, ssl.CERT_REQUIRED)

    def test_disabled_mode_does_not_use_or_change_old_trust_file(self):
        ini = self.root / "ADT.ini"
        ini.write_text(EXAMPLE.replace("https://example.invalid", self.server.url).replace(
            "language = ZF", "language = ZF\nverify_tls = false\nca_file = missing.pem\nexpired_cert_sha256 = old"))
        prior = b"invalid-old-file"
        self.trust.write_bytes(prior)
        cfg = settings(self.root)
        self.assertFalse(cfg.ca or cfg.pin)
        repair(self.root, ask=self.fail, report=lambda *_: None)
        with ADT(cfg):
            pass
        self.assertEqual(self.trust.read_bytes(), prior)
        self.assertEqual(self.server.calls, [("/sap/bc/adt/discovery", True)])

    def test_new_host_does_not_inherit_validation_mode_and_old_profile_can_opt_in(self):
        from first_run import defaults, prepare
        content, old = defaults(self.root)
        self.assertEqual(old["verify_tls"], "true")
        with loopback(self.context) as other:
            _, new = prepare(self.root, content, old, {"base_url":other.url, "password":"TEST_ONLY"})
            self.assertFalse(new.verify_tls)
            with ADT(new):
                pass
            self.assertEqual(other.calls, [("/sap/bc/adt/discovery", True)])
        strict = EXAMPLE.replace("https://example.invalid", self.server.url).replace(
            "language = ZF", "language = ZF\nverify_tls = true")
        self.assertIn("18", self.rejected(settings(self.root, content=strict), self.server))

    def test_disabled_mode_keeps_https_and_ignores_only_cert_checks(self):
        text = EXAMPLE.replace("language = ZF", "language = ZF\nverify_tls = false")
        for url in ("http://example.invalid", "https://example.invalid/a", "https://x:y@example.invalid"):
            with self.subTest(url=url), self.assertRaises(Failure):
                settings(self.root, content=text.replace("https://example.invalid", url))
        bad = text.replace("verify_tls = false", "verify_tls = invalid")
        with self.assertRaises(Failure):
            settings(self.root, content=bad)
        self.assertIsNone(settings(self.root, content=bad, local_only=True).verify_tls)

    def test_interrupted_first_launch_prompts_again_before_sending_credentials(self):
        local = self.root / "local"
        # 舊版留下設定完成註記，但從未成功擷取任何資料。
        state = marker(self.root, local, settings(self.root), "configured")
        state.parent.mkdir(parents=True)
        state.write_bytes(b"1")
        decisions = []
        initial = (self.root / "ADT.ini").read_bytes()

        def confirm(url, code, pin, source):
            self.assertEqual((url, code, pin), (self.server.url, 18, self.pin))
            self.assertFalse(source)
            self.assertFalse(self.server.calls)
            decisions.append(code)
            return len(decisions) == 2

        def dialog(old, submit, cached):
            self.assertFalse(cached)
            submit(old, lambda *_: self.fail("不應改用文字輸入"), confirm)
            return True

        with self.assertRaises(Failure):
            configure(self.root, local, show=dialog)
        self.assertEqual((self.root / "ADT.ini").read_bytes(), initial)
        self.assertFalse(self.trust.exists())
        self.assertTrue(configure(self.root, local, show=dialog))
        self.assertEqual(decisions, [18, 18])
        self.assertFalse(self.server.calls)
        with ADT(settings(self.root)) as session:
            self.assertTrue(session.pinned)
        self.assertEqual(self.server.calls, [("/sap/bc/adt/discovery", True)])

    def test_migration_confirmation_scoped_to_origin(self):
        package = self.trust.with_name("migration_pin.json")
        package.write_text(json.dumps({digest(self.server.url): self.pin}), encoding="utf-8")
        repair(self.root, ask=self.fail, report=lambda *_: None,
               confirm=lambda *_: self.fail("同網址與同指紋應直接套用"))
        self.assertEqual(settings(self.root).pin, self.pin)
        with loopback(self.context) as other:
            self.configure(other.url)
            decisions = []

            def decline(url, code, pin, source):
                self.assertEqual((url, code, pin), (other.url, 18, self.pin))
                self.assertTrue(source)
                decisions.append(False)
                return False

            with self.assertRaises(Failure):
                repair(self.root, ask=self.fail, report=lambda *_: None, confirm=decline)
            self.assertEqual(decisions, [False])
            self.assertFalse(settings(self.root).pin)
            self.assertFalse(other.calls)
        self.assertFalse(self.server.calls)

    def test_register_then_login_and_keep_host_and_port_isolated(self):
        log = io.StringIO()
        with redirect_stdout(log), redirect_stderr(log):
            repair(self.root, ask=lambda _: self.pin, report=lambda *args: print(*args))
            self.assertEqual(self.server.calls, [])
            cfg = settings(self.root)
            self.assertEqual(cfg.pin, self.pin)
            with ADT(cfg) as session:
                self.assertTrue(session.pinned)
            self.assertEqual(self.server.calls, [("/sap/bc/adt/discovery", True)])
        self.assert_private(cfg, log.getvalue())
        self.assertFalse(self.configure(self.server.url.replace("127.0.0.1", "localhost")).pin)
        with loopback(self.context) as other:
            second = self.configure(other.url)
            self.assertFalse(second.pin)
            self.rejected(second, other)

    def test_repair_cancel_and_unmatched_input_leave_no_trust(self):
        for answer in ("", "0" * 64):
            with self.subTest(cancel=not answer), self.assertRaises(Failure):
                repair(self.root, ask=lambda _: answer, report=lambda *_: None)
            self.assertFalse(self.trust.exists())
            self.assertEqual(self.server.calls, [])

    def test_changed_certificate_preserves_original_trust_and_blocks_login(self):
        repair(self.root, ask=lambda _: self.pin, report=lambda *_: None)
        before = self.trust.read_bytes()
        _, new_pin = generate_cert(self.root)
        self.assertNotEqual(new_pin, self.pin)
        # 同一組網址和連接埠改以另一份 TLS 憑證回應。
        self.context.load_cert_chain(self.root / "cert.pem", self.root / "key.pem")
        self.rejected(settings(self.root), self.server)
        with self.assertRaises(Failure):
            repair(self.root, ask=lambda _: "", report=lambda *_: None)
        self.assertEqual(self.trust.read_bytes(), before)
        self.assertEqual(self.server.calls, [])

    def test_explicit_ca_allows_trusted_server(self):
        cfg = self.configure(self.server.url, self.cert)
        with ADT(cfg) as session:
            self.assertFalse(session.pinned)
        self.assertEqual(self.server.calls, [("/sap/bc/adt/discovery", True)])
        self.assertFalse(self.trust.exists())

    def test_registered_pin_still_checked_when_system_trust_succeeds(self):
        # 新憑證已由管理員的 CA 檔信任。原有指紋不同時仍須核對，不可直接送出帳密。
        repair(self.root, ask=lambda _: self.pin, report=lambda *_: None)
        previous = self.trust.read_bytes()
        _, current = generate_cert(self.root)
        self.assertNotEqual(current, self.pin)
        cert = self.root / "cert.pem"
        self.context.load_cert_chain(cert, self.root / "key.pem")
        cfg = self.configure(self.server.url, cert)
        with self.assertRaises(Failure):
            repair(self.root, ask=self.fail, report=lambda *_: None)
        self.assertEqual(self.trust.read_bytes(), previous)
        self.rejected(cfg, self.server)
        self.trust.write_text(json.dumps({digest(self.server.url): current}), encoding="utf-8")
        with ADT(settings(self.root)):
            self.assertEqual(self.server.calls, [("/sap/bc/adt/discovery", True)])

    def test_explicit_ca_never_accepts_hostname_mismatch_even_with_pin(self):
        url = self.server.url.replace("127.0.0.1", "wrong.invalid")
        self.trust.write_text(json.dumps({digest(url): self.pin}), encoding="utf-8")
        cfg = self.configure(url, self.cert)
        # 僅指定回送位址，連線與 TLS 驗證仍使用實際 socket，且沒有 DNS 請求。
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", self.server.server_address)]
        with patch("socket.getaddrinfo", return_value=addresses):
            self.rejected(cfg, self.server)
