# sso-login.py — SRS 流程内网 SSO 自动登入（PMS / BUGS）
# 授权一次后保存凭证（storageState），后续运行免授权直接复用会话。
# 依赖：本 skill 目录下的 config/ 与 .state/；需 pip install playwright（channel=msedge 免下载浏览器）。
# 用法:
#   python scripts/sso-login.py pms            # target = pms | bugs
#   python scripts/sso-login.py pms --headed   # 有头模式，便于人工接管授权
# 退出码: 0=已登录 1=登录失败 2=遇验证码/需人工 3=配置错误

import base64
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from dpapi import unprotect

ROOT = Path(__file__).resolve().parents[1]  # srs-spec-manager 目录
STATE_FILE = ROOT / ".state" / "session-state.json"
CONFIG = ROOT / "config" / "config.yaml"
SECRET = ROOT / "config" / "secret.txt"

args = sys.argv[1:]
target = next((a for a in args if not a.startswith("--")), None)
headed = "--headed" in args
if not target:
    print("usage: python scripts/sso-login.py <pms|bugs> [--headed]", file=sys.stderr)
    sys.exit(3)


def load_config():
    if not CONFIG.exists():
        print(f"missing config: {CONFIG} (copy config.example.yaml)", file=sys.stderr)
        sys.exit(3)
    text = CONFIG.read_text(encoding="utf-8")
    import re

    def get(pattern):
        m = re.search(pattern, text, re.M)
        if not m:
            return None
        # 去掉行尾注释，否则 account 会带上 "  # SSO 账号 = ..." 导致登录被拒
        return m.group(1).split("#", 1)[0].strip().strip("'\"")

    timeout = get(r"^ {2}timeout_ms:\s*(\d+)$") or "30000"
    return {
        "account": get(r"^account:\s*(.+)$"),
        "timeout": int(timeout),
    }


def load_target(key):
    text = CONFIG.read_text(encoding="utf-8")
    import re

    # 匹配 "  key:" 及其下所有更深缩进的子项（service/probe 为 4 空格缩进）
    m = re.search(rf"(?m)^  {key}:[^\S\n]*\n((?:    .*\n?)*)", text)
    if not m:
        print(f"target '{key}' not found in config.yaml", file=sys.stderr)
        sys.exit(3)
    block = m.group(1)
    service = re.search(r'service:\s*"([^"]+)"', block)
    probe = re.search(r'probe:\s*"([^"]+)"', block)
    if not service or not probe:
        print(f"target '{key}' needs service + probe", file=sys.stderr)
        sys.exit(3)
    return {"service": service.group(1), "probe": probe.group(1)}


def decrypt_secret():
    if not SECRET.exists():
        return None
    b64 = SECRET.read_text(encoding="ascii").strip()
    if not b64:
        return None
    try:
        return unprotect(base64.b64decode(b64)).decode("utf-8")
    except Exception:
        return None


SID_HOST = "sid.ruijie.com.cn"
CAPTCHA_SEL = [
    "iframe[src*=recaptcha]",
    ".g-recaptcha",
    ".nc_container",
    ".nc_wrapper",
    "#nc_1_wrapper",
    "img[src*=captcha]",
    "[class*=slider-verify]",
    "[class*=captcha]",
]


def is_sid(u):
    return SID_HOST in u


def is_compliance(page, u):
    """SSO 通过后可能被终端合规检测（飞连）拦截，此时并非登录失败。"""
    if "sentinel.ruijie.com.cn" in u:
        return True
    try:
        return "终端合规性检测" in page.locator("body").inner_text()
    except Exception:
        return False


def _get_tgc(context):
    """读取 CAS 的 TGC cookie（SOURCEID_TGC）当前值；无则返回 None。"""
    try:
        for c in context.cookies():
            if c.get("name") == "SOURCEID_TGC" and "sid.ruijie.com.cn" in (c.get("domain") or ""):
                return c.get("value")
    except Exception:
        pass
    return None


def _any_page_logged_in(context, target_host):
    """任一标签页/内嵌 frame 已进入目标系统域。"""
    for pg in context.pages:
        for fr in pg.frames:
            try:
                u = fr.url
            except Exception:
                continue
            if not u:
                continue
            h = urlparse(u).hostname or ""
            if h and (h == target_host or h.endswith("." + target_host)):
                return True
    return False


def wait_manual_login(page, target_host, timeout_ms=600000):
    """有头模式下等待用户手动完成 SSO 登录。

    登录成功的最硬证据是 CAS 重新种下 SOURCEID_TGC（每次运行均为全新上下文，
    登录前无有效 TGC）；辅以 URL/frame 进入目标域判断。
    """
    deadline = time.time() + timeout_ms / 1000
    print(">>> 请在浏览器中完成登录，脚本将自动检测并保存凭证...", file=sys.stderr)
    context = page.context
    initial_tgc = _get_tgc(context)
    last_sig = ""
    while time.time() < deadline:
        try:
            tgc = _get_tgc(context)
            if tgc is not None and tgc != initial_tgc:
                return True
            if _any_page_logged_in(context, target_host):
                return True
            sig = f"tgc={ (tgc or '')[:12] }"
            if sig != last_sig:
                print(f"    [probe] {sig}", file=sys.stderr)
                last_sig = sig
        except Exception as e:
            print(f"    [probe-err] {e}", file=sys.stderr)
        time.sleep(2)
    return False


def has_captcha(page):
    for sel in CAPTCHA_SEL:
        try:
            if page.locator(sel).first.is_visible():
                return sel
        except Exception:
            pass
    return None


def main():
    cfg = load_config()
    tgt = load_target(target)
    target_host = urlparse(tgt["probe"]).hostname
    password = decrypt_secret()  # 可为 None：会话活着时不需要凭据

    status = 1
    note = ""
    url = ""

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=not headed)
        try:
            has_state = STATE_FILE.exists()
            ctx_kwargs = {"viewport": {"width": 1440, "height": 900}}
            if has_state:
                ctx_kwargs["storage_state"] = str(STATE_FILE)
            ctx = browser.new_context(**ctx_kwargs)
            page = ctx.new_page()
            page.set_default_timeout(cfg["timeout"])

            # 1) 打探针页判断登录态
            page.goto(tgt["probe"], wait_until="domcontentloaded")
            page.wait_for_timeout(2500)  # 给 CAS 回跳留时间
            url = page.url

            if is_compliance(page, url):
                status = 2
                note = "blocked by terminal compliance (feilian/飞连) — use --headed or the integrated browser"
            elif not is_sid(url):
                status = 0
                note = f"session alive: {url}"
            else:
                # 2) 会话失效 → 尝试凭据代填；无凭据则转人工
                if not cfg["account"] or not password:
                    if headed:
                        if wait_manual_login(page, target_host):
                            # TGC 已种下，但 CAS 回跳可能被浏览器弹窗卡住 → 主动回跳建立会话
                            page.goto(tgt["probe"], wait_until="domcontentloaded")
                            page.wait_for_timeout(3000)
                            url = page.url
                            if is_compliance(page, url):
                                status = 2
                                note = "blocked by terminal compliance (feilian/飞连)"
                            elif not is_sid(url):
                                status = 0
                                note = "manual login ok"
                            else:
                                status = 2
                                note = "login ok but cas redirect blocked"
                        else:
                            status = 2
                            note = "manual login timeout"
                    else:
                        status = 2
                        note = "session dead but no credentials configured (run set-secret.py) or use --headed"
                    if status != 0:
                        shot = ROOT / ".state" / f"login-{target}-{int(time.time() * 1000)}.png"
                        try:
                            page.screenshot(path=str(shot), full_page=True)
                        except Exception:
                            pass
                        note += f" | screenshot: {shot}"
                        print(json.dumps({"status": status, "note": note, "url": url}, ensure_ascii=False, indent=1))
                        sys.exit(2)

                else:
                    # 有凭据 → 自动代填
                    page.wait_for_load_state("domcontentloaded")
                    page.wait_for_timeout(2000)

                    captcha = has_captcha(page)
                    if captcha:
                        status = 2
                        note = "captcha present on login page"
                    else:
                        # Angular 受控表单：fill 后必须补发 input 事件并等待模型同步，
                        # 否则提交的是空密码（表现为「用户名或密码错误」）
                        page.locator("#nameInput").fill(cfg["account"])
                        pw_input = page.locator("input[type=password]:visible")
                        pw_input.fill(password)
                        page.locator("#nameInput").dispatch_event("input")
                        pw_input.dispatch_event("input")
                        page.wait_for_timeout(500)
                        page.locator("#submitBtn").click()
                        page.wait_for_timeout(4000)
                        url = page.url

                        if is_compliance(page, url):
                            status = 2
                            note = "blocked by terminal compliance (feilian/飞连) — use --headed or the integrated browser"
                        elif not is_sid(url):
                            status = 0
                            note = f"login ok: {url}"
                        else:
                            captcha = has_captcha(page)
                            err = page.evaluate(
                                "(document.body.innerText.match(/(用户名或密码|密码错误|验证码|失败|错误)[^\\n]{0,30}/) || [''])[0]"
                            )
                            if captcha:
                                status = 2
                                note = "captcha/2FA after submit"
                            else:
                                status = 1
                                note = f"login rejected: {err or page.url}"

                if status != 0 and headed:
                    # 代填失败 → 转人工接管
                    if wait_manual_login(page, target_host):
                        page.goto(tgt["probe"], wait_until="domcontentloaded")
                        page.wait_for_timeout(3000)
                        url = page.url
                        if is_compliance(page, url):
                            status = 2
                            note = "blocked by terminal compliance (feilian/飞连)"
                        elif not is_sid(url):
                            status = 0
                            note = "manual login ok (after auto-fill fail)"
                        else:
                            status = 2
                            note = "login ok but cas redirect blocked"

                if status != 0:
                    shot = ROOT / ".state" / f"login-{target}-{int(time.time() * 1000)}.png"
                    try:
                        page.screenshot(path=str(shot), full_page=True)
                    except Exception:
                        pass
                    note += f" | screenshot: {shot}"

            # 3) 成功则保存授权凭证，供后续免授权复用
            if status == 0:
                STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
                STATE_FILE.write_text(json.dumps(ctx.storage_state(), ensure_ascii=False, indent=1), encoding="utf-8")

            print(json.dumps({"status": status, "note": note, "url": page.url}, ensure_ascii=False, indent=1))
        except Exception as e:
            print(f"ERR {e}", file=sys.stderr)
            status = 2 if status == 2 else 1
            note = str(e)
            print(json.dumps({"status": status, "note": note}, ensure_ascii=False, indent=1))
        finally:
            browser.close()

    sys.exit(status)


if __name__ == "__main__":
    main()
