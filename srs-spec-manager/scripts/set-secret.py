# set-secret.py — 把 SSO 密码用 DPAPI 加密后写入 config/secret.txt
# 绑定当前 Windows 用户：换机器/换用户无法解密；文件不入库（已 gitignore）。
# 用法: python scripts/set-secret.py
#   提示输入密码时不回显。

import base64
import getpass
import sys
from pathlib import Path

from dpapi import protect

ROOT = Path(__file__).resolve().parents[1]  # srs-spec-manager 目录
SECRET = ROOT / "config" / "secret.txt"

password = getpass.getpass("Input SSO password: ")
if not password:
    print("empty password", file=sys.stderr)
    sys.exit(1)

enc = base64.b64encode(protect(password.encode("utf-8"))).decode("ascii")
SECRET.parent.mkdir(parents=True, exist_ok=True)
SECRET.write_text(enc, encoding="ascii")
print(f"OK -> {SECRET} (DPAPI, current user)")
