# dpapi.py — Windows DPAPI 加密/解密（ctypes 调 crypt32.dll，无第三方依赖）
# 用于 SSO 密码的本地加密存储：set-secret.py 加密写入 config/secret.txt，sso-login.py 解密还原。
# 绑定当前 Windows 用户（CurrentUser），换机器/换用户无法解密。

import ctypes
from ctypes import wintypes


class DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


_CRYPT32 = ctypes.windll.crypt32
_KERNEL32 = ctypes.windll.kernel32

# CRYPTPROTECT_UI_FORBIDDEN：静默加密，不弹 UI
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


def _read_blob(blob: DATA_BLOB) -> bytes:
    return ctypes.string_at(ctypes.cast(blob.pbData, ctypes.c_void_p), blob.cbData)


def _free(ptr) -> None:
    _KERNEL32.LocalFree(ctypes.cast(ptr, ctypes.c_void_p))


def protect(data: bytes) -> bytes:
    """DPAPI 加密（CurrentUser），返回密文字节。"""
    buf = ctypes.create_string_buffer(data, len(data))
    p_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    p_out = DATA_BLOB()
    ok = _CRYPT32.CryptProtectData(
        ctypes.byref(p_in), None, None, None, None, _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(p_out)
    )
    if not ok:
        raise OSError("CryptProtectData failed")
    try:
        return _read_blob(p_out)
    finally:
        _free(p_out.pbData)


def unprotect(data: bytes) -> bytes:
    """DPAPI 解密（CurrentUser），返回明文字节。"""
    buf = ctypes.create_string_buffer(data, len(data))
    p_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    p_out = DATA_BLOB()
    ok = _CRYPT32.CryptUnprotectData(
        ctypes.byref(p_in), None, None, None, None, _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(p_out)
    )
    if not ok:
        raise OSError("CryptUnprotectData failed")
    try:
        return _read_blob(p_out)
    finally:
        _free(p_out.pbData)
