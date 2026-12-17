"""ADT.ini 整檔以 Windows DPAPI CurrentUser 保護。禁止輸出明文或以明文回退寫檔。"""
from __future__ import annotations

import configparser
import ctypes
import hashlib
import hmac
import os
from pathlib import Path
import tempfile


MAGIC = b"BQ-ADT-DPAPI\x00\x01"
CONTEXT = b"Blueprint Query / ADT.ini / CurrentUser / v1\x00"
MAX_SIZE = 1024 * 1024
UI_FORBIDDEN = 0x01
UNREADABLE = ("無法解密 ADT.ini。請使用原電腦及 Windows 帳號，或在新的資料夾重新設定連線。"
              "原設定檔未變更。")


class ConfigError(Exception):
    """訊息不可包含登入資訊、檔案內容或完整路徑。"""


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.c_void_p)]


def _dpapi(data: bytes, *, decrypt: bool) -> bytes:
    if os.name != "nt":
        raise ConfigError("加密的 ADT.ini 需要 Windows 使用者資料保護服務。")
    if not data or len(data) > MAX_SIZE:
        raise ConfigError("ADT.ini 格式或大小不符，未寫入設定。")
    # 只從 Windows 系統目錄載入 DLL，不使用跨使用者的 LOCAL_MACHINE 旗標。
    crypt = ctypes.WinDLL("crypt32.dll", use_last_error=True, winmode=0x800)
    free = ctypes.WinDLL("kernel32.dll", use_last_error=True, winmode=0x800).LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
                   ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_Blob)]
    fn.restype = ctypes.c_int
    buf = ctypes.create_string_buffer(data, len(data))
    src = _Blob(len(data), ctypes.addressof(buf))
    dst = _Blob()
    try:
        ok = fn(ctypes.byref(src), None, None, None, None, UI_FORBIDDEN, ctypes.byref(dst))
        if not ok or not dst.pbData or not 0 < dst.cbData <= MAX_SIZE:
            raise ConfigError(UNREADABLE if decrypt else "Windows 無法加密 ADT.ini，未寫入明文。")
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        ctypes.memset(ctypes.addressof(buf), 0, len(data))
        if dst.pbData:
            ctypes.memset(dst.pbData, 0, dst.cbData)
            free(dst.pbData)


def protected(raw: bytes) -> bool:
    return raw.startswith(MAGIC)


def unpack(raw: bytes) -> bytes:
    if not protected(raw):
        # 僅兼容舊版 UTF-8 設定。密文版本不明、損壞或含 NUL 時拒絕回退。
        if raw.startswith(b"BQ-ADT-") or b"\0" in raw or len(raw) > MAX_SIZE:
            raise ConfigError(UNREADABLE)
        return raw
    # DPAPI 不一定會拒絕外層描述欄位的損壞，另檢查截斷、尾端多餘資料及位元變動。
    # SHA-256 只負責檔案校驗，資料保密及存取範圍由 DPAPI 負責。
    if len(raw) <= len(MAGIC) + 32 or len(raw) > MAX_SIZE + len(MAGIC) + 32:
        raise ConfigError(UNREADABLE)
    if not hmac.compare_digest(raw[-32:], hashlib.sha256(raw[:-32]).digest()):
        raise ConfigError(UNREADABLE)
    inner = _dpapi(raw[len(MAGIC):-32], decrypt=True)
    offset = len(CONTEXT)
    plain = inner[offset+32:]
    if (not inner.startswith(CONTEXT) or not plain or
            not hmac.compare_digest(inner[offset:offset+32], hashlib.sha256(plain).digest())):
        raise ConfigError(UNREADABLE)
    return plain


def read_text(path: Path) -> str:
    return unpack(path.read_bytes()).decode("utf-8-sig")


def _validate(plain: bytes) -> None:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(plain.decode("utf-8-sig"))
    except (UnicodeError, configparser.Error):
        raise ConfigError("ADT.ini 無法解析，原設定檔未變更。") from None
    if not all(parser.has_section(name) for name in ("SAP", "Query")):
        raise ConfigError("ADT.ini 缺少 SAP 或 Query 設定區段，原設定檔未變更。")


def save(path: Path, plain: bytes, *, expected: bytes | None) -> None:
    """同目錄暫存檔只含密文，讀回解密核對並比對舊版本後再原子替換。"""
    _validate(plain)
    sealed = MAGIC + _dpapi(CONTEXT + hashlib.sha256(plain).digest() + plain, decrypt=False)
    sealed += hashlib.sha256(sealed).digest()
    if not protected(sealed) or not hmac.compare_digest(unpack(sealed), plain):
        raise ConfigError("加密驗證失敗，原設定檔未變更。")
    lock = path.with_name(".bq-adt.lock")
    tmp = None
    # O_TEMPORARY 保證正常關閉或程序終止後釋放鎖檔。
    try:
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_TEMPORARY, 0o600)
    except FileExistsError:
        raise ConfigError("另一個視窗正在儲存連線設定，請稍後再試。") from None
    try:
        with tempfile.NamedTemporaryFile(prefix=".bq-adt-", suffix=".tmp", dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(sealed)
            f.flush()
            os.fsync(f.fileno())
        if not hmac.compare_digest(tmp.read_bytes(), sealed):
            raise ConfigError("密文寫入驗證失敗，原設定檔未變更。")
        if path.is_symlink() or (path.exists() and path.stat().st_nlink != 1):
            raise ConfigError("ADT.ini 不能使用檔案連結，原設定檔未變更。")
        if (path.read_bytes() if path.exists() else None) != expected:
            raise ConfigError("設定檔已由其他程式變更，請重新開啟設定。")
        if expected is None:
            tmp.rename(path)  # Windows 上若目標已存在即拒絕覆寫。
        else:
            os.replace(tmp, path)
        tmp = None
    finally:
        os.close(fd)
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def protect_existing(path: Path) -> bool:
    """在同一個 Windows 使用者下移轉舊設定，不修改任何連線參數。"""
    previous = path.read_bytes()
    plain = unpack(previous)
    _validate(plain)
    if protected(previous):
        return False
    save(path, plain, expected=previous)
    return True
