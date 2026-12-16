# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/stcubeprog.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# ---------------------------------------------------------------------------
"""STM32CubeProgrammer（ST 官方图形烧录工具）—— 打开界面，把这一行的 hex 填进「文件路径」。

跟乐鑫、华为海思一个规矩：只把工具摆好，**不点「开始烧录」**，烧不烧由人决定。

为什么不选芯片：CubeProgrammer 读 hex 的时候就带地址信息，「擦除和编程」页只认文件，
不需要像 Trusted Package Creator 那样先挑 MCU 家族。所以这里做两件事：
  1. 把 hex 路径预写进工具自己的配置（`%USERPROFILE%\\STMicroelectronics\\STM32CubeProgrammer\\
     config.properties` 的 lastDownloadFile / downloadFileList），启动后「文件路径」就是填好的；
  2. 把界面切到「擦除和编程」页，让人一眼看见路径和「开始烧录」。

界面是 JavaFX 画的（窗口类 GlassWndClass-*），UIA 读不到里面的控件，所以：
  - 填文件路径走配置，不模拟打字、不弹文件对话框；
  - 切页用真实鼠标点击（先 AttachThreadInput + SetForegroundWindow 把窗口压到最前，
    否则点击会落到压在上面的浏览器上），点完用「开始烧录」按钮的蓝色做校验。

Java properties 里 '\\' 是转义符，路径必须写成 D:\\\\work\\\\...，非 ASCII 走 \\uXXXX，
否则工具读到的路径会丢分隔符（实测会变成 D:workModuleChip...）。
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from .env import ROOT

# 本次任务要哪种语言：runZMLM88 入口按 job["lang"] 设一次（任务是串行的，模块级变量够用）
_LANG = "zh"


def _t(zh: str, en: str) -> str:
    """按本次任务语言挑一条文案：英文界面只出英文，中文界面只出中文。"""
    return en if _LANG == "en" else zh

EXE_NAME = "STM32CubeProgrammer.exe"
TOOL_DIR = Path("sdk") / "stm32cubeprog" / "bin"
TOOL_REL = TOOL_DIR / EXE_NAME
JRE_REL = TOOL_DIR / "jre" / "bin" / "glass.dll"      # 缺它 GUI 起不来（跑 tools\fix-st-jre.ps1）

MAIN_TITLE = "STM32CubeProgrammer"

# 切页靠 UIA 点左栏图标，不用写死像素：工具窗口能拉大拉小，坐标一改就点空
# 中文版页名「擦除和编程」、英文版「Erasing & Programming」，两边都要认
DOWNLOAD_WORDS = ("擦除", "Erasing", "Erase", "Programming")
PAGE_WORDS = ("编辑", "擦除", "编程", "选项字节", "安全", "加载器", "信息",
              "edit", "Erasing", "Programming", "Option", "Secure", "loader", "info")
STATUS_WORDS = ("连接", "断开", "connected", "connecting")
SKIP_TITLE_WORDS = ("未连接", "已连接", "断开", "连接中")

STEPS: list[str] = []


def log(msg: str) -> None:
    STEPS.append(str(msg))


def _where(exc: BaseException) -> str:
    import traceback
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames:
        return ""
    f = frames[-1]
    return f"{Path(f.filename).name}:{f.lineno} {f.name}()"


_U = None


def _u():
    global _U
    if _U is None:
        _U = ctypes.WinDLL("user32", use_last_error=True)
    return _U


def _k32():
    return ctypes.WinDLL("kernel32", use_last_error=True)


# ------------------------------------------------------------------ 路径 / 配置

def exe_path() -> Path:
    """网页「烧录程序」里登记的优先，其次 .env 的 ZMLM88_STM32_GUI，
    最后退回相对路径 sdk\\stm32cubeprog\\bin\\。"""
    try:
        from . import toolsdb
        hit = toolsdb.resolve_path(driver="stm32")   # data\tools.db 里网页登记的那条
        if hit:
            return hit
    except Exception:
        pass
    env = (os.getenv("ZMLM88_STM32_GUI") or "").strip().strip('"')
    if env:
        p = Path(env).expanduser()
        p = p if p.is_absolute() else (ROOT / p)
        if p.is_file():
            return p
        raise RuntimeError(_t(f".env 里的 ZMLM88_STM32_GUI 指不到文件：{p}",
                                 f"ZMLM88_STM32_GUI in .env points to a missing file: {p}"))
    p = ROOT / TOOL_REL
    if not p.is_file():
        raise RuntimeError(_t(f"没找到 {TOOL_REL.as_posix()}（相对项目根）：先跑 install.bat 装 STM32CubeProgrammer",
                                 f"{TOOL_REL.as_posix()} not found (relative to the project root) — run install.bat to install STM32CubeProgrammer"))
    return p


def jre_okZMLM88() -> bool:
    return (ROOT / JRE_REL).is_file()


def config_pathZMLM88() -> Path:
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "STMicroelectronics" / "STM32CubeProgrammer" / "config.properties"


def _jesc(p: str) -> str:
    """Java properties 值转义：反斜杠加倍，非 ASCII 转 \\uXXXX。"""
    out = []
    for ch in p:
        if ch == "\\":
            out.append("\\\\")
        elif ord(ch) < 128:
            out.append(ch)
        else:
            out.append("\\u%04x" % ord(ch))
    return "".join(out)


def prefillZMLM88(hex_path: Path) -> Path:
    """把 hex 路径写进工具配置，启动后「文件路径」即为该值。"""
    cfg = config_pathZMLM88()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    val = _jesc(str(Path(hex_path).resolve()))
    body = []
    seen = set()
    if cfg.is_file():
        for line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
            head = line.split("=", 1)[0]
            if head in ("lastDownloadFile", "downloadFileList"):
                body.append(f"{head}={val}")
                seen.add(head)
            else:
                body.append(line)
    for key in ("lastDownloadFile", "downloadFileList"):
        if key not in seen:
            body.append(f"{key}={val}")
    cfg.write_text("\n".join(body) + "\n", encoding="ascii", errors="strict")
    log(f"配置已写入 {cfg}")
    log(f"lastDownloadFile = {hex_path}")
    return cfg


# ------------------------------------------------------------------ 进程 / 窗口

def find_windowZMLM88() -> int:
    u = _u()
    hits: list[int] = []
    CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lp):
        n = u.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value == MAIN_TITLE:
                r = wintypes.RECT()
                u.GetWindowRect(hwnd, ctypes.byref(r))
                if (r.right - r.left) > 400 and (r.bottom - r.top) > 300:
                    hits.append(int(hwnd))
        return True

    u.EnumWindows(CB(cb), 0)
    return hits[0] if hits else 0


def wait_windowZMLM88(timeout: float = 60.0) -> int:
    end = time.time() + max(10.0, timeout)
    while time.time() < end:
        h = find_windowZMLM88()
        if h:
            return h
        time.sleep(1.0)
    return 0


def close_toolZMLM88() -> int:
    """先关掉已经开着的：它退出时会把配置写回去，不先关会把刚填的路径冲掉。"""
    n = 0
    for _ in range(3):
        h = find_windowZMLM88()
        if not h:
            break
        pid = wintypes.DWORD(0)
        _u().GetWindowThreadProcessId(h, ctypes.byref(pid))
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid.value)],
                       capture_output=True, timeout=15)
        n += 1
        time.sleep(1.5)
    if n:
        log(f"关掉已开着的 STM32CubeProgrammer（{n} 次）")
    return n


def launchZMLM88() -> subprocess.Popen:
    exe = exe_path()
    return subprocess.Popen([str(exe)], cwd=str(exe.parent),
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, close_fds=True)


def raise_windowZMLM88(h: int) -> bool:
    u, k32 = _u(), _k32()
    fg = u.GetForegroundWindow()
    tid_fg = u.GetWindowThreadProcessId(fg, None) if fg else 0
    tid_me = k32.GetCurrentThreadId()
    attached = False
    if tid_fg and tid_fg != tid_me:
        attached = bool(u.AttachThreadInput(tid_me, tid_fg, True))
    try:
        u.ShowWindow(h, 5)          # SW_SHOW
        u.BringWindowToTop(h)
        u.SetForegroundWindow(h)
    finally:
        if attached:
            u.AttachThreadInput(tid_me, tid_fg, False)
    time.sleep(0.5)
    return u.GetForegroundWindow() == h


# ------------------------------------------------------------------ 切页（UIA 点左栏图标）

def _uia_window(h: int):
    from pywinauto import Application
    app = Application(backend="uia").connect(handle=h, timeout=8)
    return app.window(handle=h)


def _toolbar_texts(w) -> list[str]:
    """顶栏里那几段短文本（页名、连接状态都在里面）。英文版系统上页名是 "Erasing & Programming"。"""
    out: list[str] = []
    try:
        for tb in w.descendants(control_type="ToolBar"):
            try:
                kids = tb.children()
            except Exception:
                continue
            for c in kids:
                try:
                    n = (c.window_text() or "").strip()
                except Exception:
                    continue
                if not n or len(n) > 28:
                    continue
                if n in SKIP_TITLE_WORDS or any(k.lower() in n.lower() for k in STATUS_WORDS):
                    continue                      # 「未连接 / Not connected」这类不是页名
                out.append(n)
    except Exception:
        pass
    return out


def page_titleZMLM88(w) -> str:
    """当前是哪一页：顶栏里像页名的那段文字。

    不靠 automation_id（JavaFX 编号重启就变），也不写死中文——中文版是「擦除和编程」，
    英文版是 "Erasing & Programming"，两边都认。
    """
    texts = _toolbar_texts(w)
    for n in texts:
        if any(k.lower() in n.lower() for k in PAGE_WORDS):
            return n
    return texts[0] if texts else ""


def _is_download(t: str) -> bool:
    return any(k in t for k in DOWNLOAD_WORDS)


def on_download_page(h: int) -> bool:
    try:
        return _is_download(page_titleZMLM88(_uia_window(h)))
    except Exception as e:
        log(f"读不到工具当前页面（{_where(e)}）")
        return False


def _rail_buttons(w):
    """左栏那排图标按钮（40~60 见方、贴着左边），从上到下排好。"""
    try:
        wr = w.rectangle()
    except Exception:
        return []
    out = []
    for c in w.descendants(control_type="Button"):
        try:
            r = c.rectangle()
            if (38 <= r.width() <= 62 and 38 <= r.height() <= 62
                    and (r.left - wr.left) < 100):
                out.append((r.top, c))
        except Exception:
            continue
    out.sort(key=lambda x: x[0])
    return [c for _, c in out][:5]


def shown_pathZMLM88(w) -> str:
    """界面上「文件路径」那一格现在写的是谁（用来确认真的填进去了）。"""
    try:
        for c in w.descendants():
            try:
                n = c.window_text() or ""
            except Exception:
                continue
            low = n.lower()
            if len(n) > 3 and (".hex" in low or ".bin" in low or ".elf" in low):
                return n
    except Exception:
        pass
    return ""


def goto_download_pageZMLM88(h: int, tries: int = 2) -> bool:
    """点左栏图标切到「擦除和编程」（文件路径就在这页）。"""
    if on_download_page(h):
        return True
    for i in range(max(1, tries)):
        try:
            w = _uia_window(h)
        except Exception as e:
            log(f"连不上工具窗口（{_where(e)}），没切页")
            return False
        for idx, btn in enumerate(_rail_buttons(w)[:3], 1):
            try:
                btn.click_input()
            except Exception:
                continue
            time.sleep(1.2)
            t = page_titleZMLM88(w)
            if _is_download(t):
                log(f"已切到「{t}」页（左栏第 {idx} 个图标）")
                return True
        time.sleep(0.8)
    log("没切到「擦除和编程」页，点一下左栏第 2 个图标就能看到已填好的「文件路径」")
    return False


# ------------------------------------------------------------------ 对外

def runZMLM88(job: dict, hex_path: Path, mode: str = "inject", timeout: int = 90,
        keep_open: bool = False) -> dict:
    """STM32 这一行：开 CubeProgrammer → 「文件路径」填好 hex → 不点开始烧录。"""
    global _LANG
    _LANG = "en" if str(job.get("lang") or "").lower().startswith("en") else "zh"
    STEPS.clear()
    t0 = time.time()
    hex_path = Path(hex_path) if hex_path else None
    log(f"准备：芯片 {str(job.get('mcu') or '未填')} / 文件 {hex_path.name if hex_path else '无'}")
    try:
        exe = exe_path()
        log(f"工具：{exe}")
        if not jre_okZMLM88():
            raise RuntimeError(_t("CubeProgrammer 自带的 JRE 不全（缺 bin\\jre\\bin\\glass.dll），"
                                  "先跑 tools\\fix-st-jre.ps1 修，再点注入",
                                  "CubeProgrammer's bundled JRE is incomplete (missing bin\\jre\\bin\\glass.dll) — "
                                  "run tools\\fix-st-jre.ps1, then press Inject again"))

        if not keep_open:
            close_toolZMLM88()
        filled = False
        # prepare 只是「别点开始烧录」，路径照样要填好 —— 以前 prepare 直接跳过预填，
        # 网页点「注入」永远是 prepare，于是 CubeProgrammer 里文件路径一直是空的。
        if hex_path is not None and Path(hex_path).is_file():
            prefillZMLM88(hex_path)
            filled = True
        elif hex_path is not None:
            log(f"文件不存在，跳过预填：{hex_path}")

        proc = launchZMLM88()
        log(f"启动 {exe.name}（pid {proc.pid}）")
        h = wait_windowZMLM88(timeout=min(70, max(30, timeout)))
        if not h:
            raise RuntimeError(_t("STM32CubeProgrammer 主界面没起来（GUI 是否被 JRE 缺文件挡住？）",
                                 "STM32CubeProgrammer's main window did not come up (is the GUI blocked by the broken JRE?)"))
        log(f"主窗口 0x{h:X}")
        time.sleep(3.0)
        front = raise_windowZMLM88(h)
        page = goto_download_pageZMLM88(h)
        if page and filled:
            seen = ""
            try:
                seen = shown_pathZMLM88(_uia_window(h))
            except Exception:
                pass
            if seen:
                log(f"界面里「文件路径」= {seen}")
                if Path(seen).name.lower() != hex_path.name.lower():
                    log(f"注意：界面里的文件名和要填的 {hex_path.name} 不一样")
            else:
                log("界面里没读到「文件路径」文本（认不出也正常，配置里已经写好了）")

        if filled:
            msg = (f"STM32CubeProgrammer 已打开，「文件路径」已填 {hex_path.name}；"
                   f"接好 ST-LINK 点「开始烧录」")
        else:
            msg = "STM32CubeProgrammer 已打开，这一行没有可用的附件，「文件路径」没填（先在「附件」列上传）"
        if not page:
            msg += "；界面没跳到「擦除和编程」页，点左栏第二个图标即可看到已填好的路径"
        if not front:
            msg += "；窗口没能压到最前，任务栏点一下"
        return {"status": "ok", "elapsed": time.time() - t0, "message": msg,
                "tail": "\n".join(STEPS)}
    except Exception as exc:
        where = _where(exc)
        if where:
            STEPS.append("出错位置：" + where)
        return {"status": "failed", "elapsed": time.time() - t0,
                "message": f"{type(exc).__name__}: {exc}",
                "tail": "\n".join(STEPS)}


def _cli() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="STM32CubeProgrammer 体检 / 预填")
    ap.add_argument("--probe", action="store_true", help="只查 exe、JRE、配置路径，不开界面")
    ap.add_argument("--file", default="", help="填这个文件并打开界面")
    ap.add_argument("--keep", action="store_true", help="不关已开着的实例")
    args = ap.parse_args()

    if args.probe:
        try:
            exe = exe_path()
            print("exe  :", exe, "存在" if exe.is_file() else "缺失")
            print("JRE  :", "完整" if jre_okZMLM88() else "缺 glass.dll（跑 tools\\fix-st-jre.ps1）")
            print("配置 :", config_pathZMLM88(), "存在" if config_pathZMLM88().is_file() else "还没生成（首启后会有）")
            return 0
        except Exception as exc:
            print("[ERROR]", exc)
            return 2

    if not args.file:
        print("用 --file <hex> 或 --probe")
        return 2
    res = runZMLM88({}, Path(args.file), mode="inject", timeout=90, keep_open=args.keep)
    print("[%s] %s" % (res["status"], res["message"]))
    if res.get("tail"):
        print(res["tail"])
    return 0 if res["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(_cli())