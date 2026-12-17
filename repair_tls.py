"""移機後只進行 TLS 交握，確認指紋後才登記目前網址。"""
import hashlib
import hmac
import json
import re
import socket
import ssl
from urllib.parse import urlsplit
import sys
from pathlib import Path
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from connection import ROOT, settings, digest, Failure
from snapshot import write_atomic


def repair(root=ROOT, ask=input, cfg=None, report=print, confirm=None):
    cfg = cfg or settings(root)
    if cfg.verify_tls is False:
        report("此連線未啟用伺服器憑證驗證，未檢查或變更信任資料。")
        return
    u = urlsplit(cfg.url)
    folder = root / "local"
    path = folder / "trust.json"
    package = folder / "migration_pin.json"
    before = path.read_bytes() if path.is_file() else None
    existing = json.loads(before.decode("utf-8-sig")) if before is not None else {}
    provided = json.loads(package.read_text(encoding="utf-8-sig")) if package.is_file() else {}
    if not isinstance(existing, dict) or not isinstance(provided, dict):
        raise Failure("指紋檔格式異常，未修改。")
    key = digest(cfg.url)
    report("目前的 SAP 網址", cfg.url)
    if not before:
        report("本機尚無已登記的指紋檔。")
    if provided and key not in provided:
        report("此網址或連接埠與移機來源不同。")
    elif not cfg.pin and before:
        report("目前網址尚未登記。")

    def handshake(ctx):
        with socket.create_connection((u.hostname, u.port or 443), timeout=min(cfg.timeout, 12)) as sock:
            with ctx.wrap_socket(sock, server_hostname=u.hostname) as tls:
                return hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()

    ctx = ssl.create_default_context()
    if cfg.ca:
        try:
            ctx.load_verify_locations(cafile=cfg.ca)
        except (OSError, ValueError) as exc:
            raise Failure("無法載入 CA 檔案。請選擇管理員提供的 PEM 檔。") from exc
    try:
        actual = handshake(ctx)
        if cfg.pin and not hmac.compare_digest(actual, cfg.pin):
            raise Failure("憑證與已登記指紋不同。請向管理員核對新指紋後再更新進階設定。")
        report("HTTPS 驗證正常，無需例外。")
        return
    except ssl.SSLCertVerificationError as exc:
        code = exc.verify_code
        report("驗證代碼",code)
        if exc.verify_code not in (10,18,19,20,21):
            raise Failure(f"憑證錯誤 {exc.verify_code}，請確認網址、主機名稱和系統時間。")
    value = handshake(ssl._create_unverified_context())
    if cfg.pin:
        if not hmac.compare_digest(cfg.pin,value):
            raise Failure("伺服器憑證與已登記指紋不同。請先向管理員核對，未覆蓋原設定。")
        report("已登記的憑證指紋相符。")
        return
    matches = [k for k,v in provided.items() if isinstance(v,str) and v==value]
    if key in matches:
        report("已核對原機網址及憑證指紋，兩者相符。")
    elif confirm is not None:
        source = ""
        if matches:
            source = "與原機憑證相符，但網址或連接埠不同，請重新確認此環境。"
        elif provided:
            source = "此憑證與移機來源不同，請確認此環境的指紋。"
        if not confirm(cfg.url, code, value, source):
            raise Failure("未登記憑證，尚未登入。請向管理員核對，或在進階設定指定 CA 檔案。")
    elif matches:
        report("原機憑證指紋相符，但網址不同。請確認上述網址為同一套授權 SAP 系統。")
        if ask("確認登記這個網址請輸入 YES，其他輸入會取消  ").strip() != "YES":
            raise Failure("已取消，未變更設定。")
    else:
        report("目前憑證與移機來源不同，或未附來源指紋。請透過獨立管道向 SAP 管理員索取此主機的 SHA-256。")
        expected = re.sub(r"[:\s]","",ask(f"憑證驗證未通過（代碼 {code}）。請向該環境管理員核對並輸入此主機憑證的 SHA-256。取消可返回設定並指定 CA 檔案。")).lower()
        if not re.fullmatch("[0-9a-f]{64}",expected) or not hmac.compare_digest(expected,value):
            raise Failure("未輸入或指紋不符，沒有變更設定。")
    if (path.read_bytes() if path.exists() else None)!=before:
        raise Failure("指紋檔已更新，請重試。")
    existing[key]=value
    write_atomic(path,json.dumps(existing).encode("utf8"))
    report("已登記此網址的憑證指紋。")

if __name__=="__main__":
    try:
        repair()
        print("請重新執行 Blueprint Query.bat。此次檢查未傳送 SAP 帳密。")
    except Failure as exc:
        raise SystemExit(str(exc))
    except (OSError,ValueError,EOFError) as exc:
        raise SystemExit("無法完成，請檢查網路、檔案權限和指紋檔。"+type(exc).__name__)
