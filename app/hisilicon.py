# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/hisilicon.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# ---------------------------------------------------------------------------
"""华为海思（HiSilicon）烧录工具自动化 —— BurnTool（Qt5，只能走 UIA）。

网页上点「注入到编程器」，如果这一行是华为海思品类（或无线的 WS / Sparta 这类芯片），
就打开 `sdk\\BurnTool\\BurnTool.exe`（老装法的 `sdk\\BurnTool_26.03.3\\` 也认），按这一行的芯片选好 Chip List 点 OK，
再把这一行的烧录文件塞进文件列表，**不点 Start burn**（写不写由人决定），跟乐鑫那边一个规矩。

为什么不能用 Win32 消息：这是 Qt5 程序，界面全画在同一个 HWND 里，没有原生子控件。
但 Qt5 自带的无障碍桥是开着的，pywinauto 的 uia 后端能读到 ComboBox / Button / QTableView，
所以这里一律走 UIA；需要点按钮时优先 Invoke，不行再用真实鼠标点。
"""

from __future__ import annotations

import ctypes
import os
import re
import subprocess
import time
from pathlib import Path

from .env import ROOT

# 本次任务要哪种语言：runZMLM88 入口按 job["lang"] 设一次（任务是串行的，模块级变量够用）
_LANG = "zh"


def _t(zh: str, en: str) -> str:
    """按本次任务语言挑一条文案：英文界面只出英文，中文界面只出中文。"""
    return en if _LANG == "en" else zh

TOOL_REL = Path("sdk") / "BurnTool" / "BurnTool.exe"
TOOL_REL_OLD = Path("sdk") / "BurnTool_26.03.3" / "BurnTool.exe"   # 老安装脚本解出来的目录名，兼容旧装

# 老表里这些芯片名就归华为海思这一段
HS_CHIP_WORDS = ("WS63", "WS53", "WS39", "WS22", "WS21", "SPARTA", "SWAN", "TG0", "TG1",
                 "TG2", "LUOFU", "XILING", "EMEI", "NB1X", "MELODY", "MCU", "HI", "BS2", "2982")

STARTUP_TITLE = "Burn Tools"
MAIN_TITLE = "BurnTool"

# 工具「Burn Tools」对话框里 Chip List 的先后（只影响网页下拉的排序，名单仍以 ini 为准）
CHIP_LIST_ORDER = ("LUOFU", "MCU", "MELODY", "NB1X", "SW21", "SW22", "SW22-COMUSB", "SW39",
                   "SWAN", "SPARTA", "TG0", "TG1", "TG2", "WS53", "WS63", "WS63-TCP", "XILING")

STEPS: list[str] = []


def log(msg: str) -> None:
    STEPS.append(str(msg))


def _where(exc: BaseException) -> str:
    """出错的那一行（文件:行号 函数），写进任务日志，省得只看到一句话不知道哪坏的。"""
    import traceback
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames:
        return ""
    f = frames[-1]
    return f"{Path(f.filename).name}:{f.lineno} {f.name}()  {f.line or ''}".strip()


# ------------------------------------------------------------------ 路径 / 芯片表

def _default_exe() -> Path:
    """默认的 BurnTool 位置：网页「烧录程序」里登记的优先，其次 sdk\\BurnTool
    （新安装脚本的目录名），再退到 sdk\\BurnTool_26.03.3（老版本解压出来的名字），
    都没有就把新路径报出去。"""
    try:
        from . import toolsdb
        hit = toolsdb.resolve_path(driver="hs")      # data\tools.db 里网页登记的那条
        if hit:
            return hit
    except Exception:
        pass
    for rel in (TOOL_REL, TOOL_REL_OLD):
        p = ROOT / rel
        if p.is_file():
            return p
    return ROOT / TOOL_REL


def tool_dir() -> Path:
    """工具目录（读 configure\\*.ini 用）。exe 找不到也不抛，退回默认目录免得读表直接崩。"""
    try:
        return exe_path().parent
    except Exception:
        return _default_exe().parent


def exe_path() -> Path:
    try:
        from . import toolsdb
        hit = toolsdb.resolve_path(driver="hs")
    except Exception:
        hit = None
    if hit:
        return hit
    exe = os.getenv("ZMLM88_HS_TOOL_EXE") or ""
    p = Path(exe) if exe else _default_exe()
    if not p.is_file():
        raise RuntimeError(_t(f"华为海思烧录工具不存在：{p}（应在 {ROOT / TOOL_REL}）",
                                 f"HiSilicon BurnTool not found: {p} (expected at {ROOT / TOOL_REL})"))
    return p


def chip_tableZMLM88() -> dict[str, int]:
    """从 configure\\config_all_chip_type.ini 读「芯片名 → ChipTypeId」，不写死。"""
    ini = tool_dir() / "configure" / "config_all_chip_type.ini"
    out: dict[str, int] = {}
    try:
        text = ini.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return out
    for m in re.finditer(r"^CONFIG_ID(\d+)=(\d+)\s*$", text, re.M):
        idx, cid = m.group(1), int(m.group(2))
        nm = re.search(rf"^CHIP_NAME{idx}=(.+)$", text, re.M)
        if nm:
            out[nm.group(1).strip()] = cid
    return out


def _alnum(s: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", str(s or "").upper())


def _near(a: str, b: str) -> bool:
    """编辑距离是不是 ≤1（表里手写成 W63、工具里叫 WS63 这种少打一个字母的情况）。

    [ZMLM88 独有实现 #4] 芯片名容错：BurnTool 的 Chip List 名字必须一字不差才能选中，
    这里靠「编辑距离 ≤1 + 前缀包含」把手写的 WS63 / W63 / w63-comusb 都收进同一支。
    """
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        return sum(1 for x, y in zip(a, b) if x != y) == 1
    if la > lb:
        a, b, la, lb = b, a, lb, la
    i = 0
    while i < la and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def norm_chipZMLM88(chip: str) -> str:
    """把表里写的芯片名对到工具里的 Chip List 名字。"""
    want = re.sub(r"[\s_\-]+", "", str(chip or "")).upper()
    if not want:
        return ""
    table = chip_tableZMLM88()
    for name in table:
        if re.sub(r"[\s_\-]+", "", name).upper() == want:
            return name
    for name in table:                      # WS63-COMUSB 之类带后缀的写法
        key = re.sub(r"[\s_\-]+", "", name).upper()
        if want.startswith(key) or key.startswith(want):
            return name
    near = [n for n in table if _near(_alnum(n), _alnum(want))]   # 少打/多打一个字母
    if len(near) == 1:
        return near[0]
    return str(chip or "").strip()


def chip_optionsZMLM88() -> list[str]:
    """网页「芯片」格下拉用的候选：工具芯片表里那些先按 Chip List 的顺序排，其余按名字排。

    名单本身还是从 config_all_chip_type.ini 读，这里只决定先给谁看
    （CHIP_LIST_ORDER 就是 BurnTool「Burn Tools」对话框里那一列，照抄工具的先后）。
    """
    table = chip_tableZMLM88()
    by_up = {n.upper(): n for n in table}
    head = [by_up[k] for k in CHIP_LIST_ORDER if k in by_up]
    tail = sorted([n for n in table if n not in head], key=lambda s: s.upper())
    return head + tail


def is_hs(mcu: str, group: str = "") -> bool:
    """这一段是不是归华为海思烧录工具管。"""
    g = str(group or "")
    if any(w in g for w in ("海思", "HiSilicon", "Hisilicon", "HISILICON")):
        return True
    up = re.sub(r"[\s_\-]+", "", str(mcu or "")).upper()
    if not up:
        return False
    table = {re.sub(r"[\s_\-]+", "", n).upper() for n in chip_tableZMLM88()}
    if up in table:
        return True
    return any(up.startswith(w) for w in HS_CHIP_WORDS if len(w) > 2)


def current_chipZMLM88() -> str:
    """config_chip_type.ini 里记着的当前芯片（上次用过的那颗）。"""
    ini = tool_dir() / "configure" / "config_chip_type.ini"
    try:
        text = ini.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""
    m = re.search(r"CurrentChipTypeId\s*=\s*(\d+)", text)
    if not m:
        return ""
    cid = int(m.group(1))
    for name, i in chip_tableZMLM88().items():
        if i == cid:
            return name
    return ""


def set_chipZMLM88(chip: str) -> None:
    """先把当前芯片写进 config_chip_type.ini —— 启动对话框就会默认选中它。"""
    name = norm_chipZMLM88(chip)
    table = chip_tableZMLM88()
    if name not in table:
        raise RuntimeError(_t(f"BurnTool 里没有「{chip}」这个芯片（可选：{'、'.join(sorted(table))}）",
                                 f"BurnTool has no chip \"{chip}\" (available: {', '.join(sorted(table))})"))
    ini = tool_dir() / "configure" / "config_chip_type.ini"
    ini.write_text(f"[ChipType]\nCurrentChipTypeId={table[name]}\n", encoding="utf-8")


# ------------------------------------------------------------------ 进程

def _tasklist() -> list[int]:
    try:
        # 注意：万一 tasklist 起不来或没输出，stdout 会是 None —— 以前这里直接 splitlines()
        # 就抛 AttributeError: 'NoneType' object has no attribute 'splitlines'，整条任务瞬间失败。
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH", "/FI", "IMAGENAME eq BurnTool.exe"],
                             capture_output=True, text=True, timeout=10).stdout or ""
    except Exception:
        return []
    pids = []
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == "burntool.exe":
            try:
                pids.append(int(parts[1]))
            except Exception:
                pass
    return pids


def close_toolZMLM88() -> int:
    pids = _tasklist()
    for pid in pids:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                       capture_output=True, timeout=15)
    if pids:
        time.sleep(1.0)
        log(f"关掉已开的华为海思烧录工具（{len(pids)} 个进程）")
    return len(pids)


def launchZMLM88(exe: Path | None = None):
    exe = Path(exe or exe_path())
    return subprocess.Popen([str(exe)], cwd=str(exe.parent),
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, close_fds=True)


# ------------------------------------------------------------------ 窗口

def _app(pid: int | None = None):
    from pywinauto import Application
    if pid:
        return Application(backend="uia").connect(process=pid, timeout=10)
    return Application(backend="uia").connect(path=str(exe_path()), timeout=10)


def _pid_of(hwnd: int) -> int:
    u = _u()
    pid = ctypes.c_ulong(0)
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _popups(pid: int) -> list[int]:
    """这个进程自己的 Qt 弹出层（Option 菜单是独立的 QMenu 窗口，不在主窗的 UIA 子树里）。"""
    import ctypes as C
    from ctypes import wintypes
    u = _u()
    out: list[int] = []

    @C.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        p = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, C.byref(p))
        if p.value == pid:
            cls = C.create_unicode_buffer(256)
            u.GetClassNameW(h, cls, 256)
            if "Popup" in cls.value or cls.value == "QMenu":
                out.append(int(h))
        return True

    u.EnumWindows(cb, 0)
    return out


def _hit_escape() -> None:
    u = _u()
    u.keybd_event(0x1B, 0, 0, 0)
    u.keybd_event(0x1B, 0, 2, 0)
    time.sleep(0.3)


def chip_dialog(win):
    """点 Option → Change chip，返回「Burn Tools」选芯片对话框（没弹出来返 None）。

    Option 菜单是 Qt 自己的弹出窗（类名带 Popup / QMenu），UIA 里挂在桌面而不是主窗下面，
    所以先 Click 上去，再按进程找那个弹层，最后点里面的 Change chip。
    """
    from pywinauto import Application
    hwnd = int(win.handle)
    pid = _pid_of(hwnd)
    _hit_escape()
    _raise(hwnd)
    time.sleep(0.5)

    bars = win.descendants(control_type="MenuBar")
    if not bars:
        return None
    mb = max(bars, key=lambda b: len(b.children()))
    opt = [i for i in mb.children() if i.window_text().strip().lower() == "option"]
    if not opt:
        return None
    opt[0].click_input()

    pop = 0
    end = time.time() + 4
    while time.time() < end and not pop:
        for h in _popups(pid):
            if _u().IsWindowVisible(h):
                pop = h
                break
        time.sleep(0.15)
    if not pop:
        return None
    try:
        app = Application(backend="uia").connect(handle=pop, timeout=5)
        menu = app.window(handle=pop)
        items = [c for c in menu.descendants(control_type="MenuItem") if c.window_text().strip()]
        hit = [c for c in items if "chip" in c.window_text().lower()] or items
        if not hit:
            _hit_escape()
            return None
        hit[0].click_input()
    except Exception:
        _hit_escape()
        return None

    end = time.time() + 8
    while time.time() < end:
        try:
            for c in win.descendants(control_type="Window"):
                if c.class_name() == "BurnDlg::ChangeChip":
                    return _spec(int(c.handle))
        except Exception:
            pass
        time.sleep(0.3)
    return None


def switch_chipZMLM88(win, chip: str, timeout: int = 25) -> str:
    """在已经开着的工具里把芯片切过去：Option → Change chip → Chip List 选好 → OK。

    切完这个工具会把主界面整个重建（类名可能从 BurnDlg::BurnDlg3X 变成 BurnDlg::BurnDlg 之类），
    返回切完之后的芯片名（读 config_chip_type.ini 核对，工具点 OK 时会自己写这个文件）。
    """
    want = norm_chipZMLM88(chip)
    dlg = chip_dialog(win)
    if dlg is None:
        raise RuntimeError(_t("没打开 Option → Change chip 那个选芯片框",
                                 "The Option → Change chip dialog did not open"))
    combo = dlg.child_window(control_type="ComboBox")
    try:
        combo.select(want)
    except Exception:
        try:
            combo.click_input()
            time.sleep(0.4)
            dlg.child_window(title=want, control_type="ListItem").click_input()
        except Exception:
            raise RuntimeError(_t(f"选不了芯片「{want}」", f"Cannot select chip \"{want}\""))
    time.sleep(0.4)
    ok = [b for b in dlg.descendants(control_type="Button") if b.window_text().strip() in ("OK", "确定")]
    if not ok:
        raise RuntimeError(_t("选芯片框里没找到 OK 按钮", "No OK button in the chip dialog"))
    try:
        ok[0].invoke()
    except Exception:
        ok[0].click_input()

    end = time.time() + timeout
    while time.time() < end:
        if not any(c.class_name() == "BurnDlg::ChangeChip" for c in _main_children_windows(win)):
            break
        time.sleep(0.3)
    time.sleep(1.0)
    return current_chipZMLM88() or want


def _main_children_windows(win) -> list:
    try:
        return win.descendants(control_type="Window")
    except Exception:
        return []


def _u():
    return ctypes.WinDLL("user32")


def _raise(h: int) -> bool:
    """压到浏览器前面（后台进程抢前台常被 Windows 拦，跟乐鑫那边同一套三步走）。"""
    u = _u()
    try:
        u.SetWindowPos(h, -1, 0, 0, 0, 0, 0x0001 | 0x0002)
        u.BringWindowToTop(h)
        u.SetForegroundWindow(h)
        if u.GetForegroundWindow() == h:
            u.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0001 | 0x0002)
            return True
        fg = u.GetForegroundWindow()
        tid_fg = u.GetWindowThreadProcessId(fg, None) if fg else 0
        tid_win = u.GetWindowThreadProcessId(h, None)
        k32 = ctypes.WinDLL("kernel32")
        tid_self = k32.GetCurrentThreadId()
        attached = []
        for tid in (tid_fg, tid_win):
            if tid and tid != tid_self:
                try:
                    if u.AttachThreadInput(tid_self, tid, True):
                        attached.append(tid)
                except Exception:
                    pass
        try:
            u.BringWindowToTop(h)
            u.SetForegroundWindow(h)
        finally:
            for tid in attached:
                try:
                    u.AttachThreadInput(tid_self, tid, False)
                except Exception:
                    pass
        ok = u.GetForegroundWindow() == h
        u.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0001 | 0x0002)
        if not ok:
            u.FlashWindow(h, True)
        return ok
    except Exception:
        return False


def _find(win, suffix: str, control_type: str):
    """Qt 给每个控件起的 auto_id 都带类名前缀（BurnDlg3X. / WifiBurnDlg.），按后缀找才不挑芯片。

    pywinauto 的 child_window 不支持正则 auto_id，这里直接扫一遍后代再比后缀。
    """
    for c in win.descendants(control_type=control_type):
        try:
            aid = c.element_info.automation_id or ""
        except Exception:
            continue
        if aid.endswith(suffix):
            return c
    raise RuntimeError(_t(f"界面里找不到 {suffix}（控件可能还没画出来）",
                                 f"Cannot find {suffix} in the UI (the control may not be drawn yet)"))


def _spec(handle: int):
    """把句柄变成能 child_window 的 WindowSpecification（直接拿到的 UIAWrapper 没有这方法）。"""
    from pywinauto import Application
    app = Application(backend="uia").connect(handle=handle, timeout=10)
    return app.window(handle=handle)


def _main_windows():
    """枚举所有 BurnTool 主窗（Qt 的选芯片对话框是它的子窗，不是桌面顶层窗）。"""
    from pywinauto import Desktop
    out = []
    for w in Desktop(backend="uia").windows():
        try:
            cls = w.class_name()
            if cls == "BurnDlg::ChangeChip":
                continue
            if cls.startswith("BurnDlg::") or (
                    w.window_text() == MAIN_TITLE and w.rectangle().width() > 300):
                out.append(w)
        except Exception:
            continue
    return out


def startup_dialogZMLM88(timeout: int = 40):
    """等「Burn Tools」选芯片对话框（它是主窗里的一个子窗）。"""
    end = time.time() + timeout
    while time.time() < end:
        for win in _main_windows():
            try:
                for c in win.descendants(control_type="Window"):
                    if c.class_name() == "BurnDlg::ChangeChip":
                        return c
            except Exception:
                pass
        time.sleep(0.5)
    return None


def main_windowZMLM88(timeout: int = 40):
    """等主界面（不同芯片的界面类名不一样：BurnDlg::BurnDlg3X / BurnDlg::BurnDlg …）。"""
    end = time.time() + timeout
    while time.time() < end:
        wins = _main_windows()
        if wins:
            w = wins[0]
            try:
                return _spec(int(w.handle))
            except Exception:
                return w
        time.sleep(0.5)
    return None


def fill_startup_dialogZMLM88(dlg, chip: str) -> str:
    """在选芯片对话框里挑好 Chip List 再点 OK；返回最终选中的芯片名。"""
    want = norm_chipZMLM88(chip) or current_chipZMLM88()
    combo = dlg.child_window(auto_id="BurnDlg::MyComboBox", control_type="ComboBox")
    if not combo.exists():
        combo = dlg.child_window(control_type="ComboBox")
    got = ""
    try:
        got = combo.window_text().strip()
    except Exception:
        pass
    if want and got and got.upper() != want.upper():
        try:
            combo.select(want)
        except Exception:
            try:
                combo.click_input()
                time.sleep(0.3)
                dlg.child_window(title=want, control_type="ListItem").click_input()
            except Exception:
                raise RuntimeError(_t(f"选不了芯片「{want}」（对话框里现在是「{got}」）",
                                 f"Cannot select chip \"{want}\" (the dialog shows \"{got}\")"))
        time.sleep(0.4)
        try:
            got = combo.window_text().strip()
        except Exception:
            got = want
    ok = dlg.child_window(title="OK", control_type="Button")
    try:
        ok.invoke()
    except Exception:
        ok.click_input()
    end = time.time() + 15
    while time.time() < end and dlg.exists():
        time.sleep(0.3)
    if dlg.exists():
        try:
            ok.click_input()
        except Exception:
            pass
        time.sleep(1.5)
    return got


def add_fileZMLM88(win, path: Path) -> str:
    """点 Select file → 在系统「打开」对话框里填路径 → 打开，等文件出现在列表里。"""
    target = str(path).replace("\\", "/")

    # 先把工具压到前台再点：这个「打开」框是模态子窗，工具不在前面时真实鼠标点击会落到别的程序上
    _raise(int(win.handle))
    time.sleep(0.6)
    old = {int(c.handle) for c in _main_children_windows(win)}

    btn = _find(win, "centralwidget.btnSelectFile", "Button")
    btn.invoke()
    time.sleep(1.2)

    dlg = None
    end = time.time() + 15
    while time.time() < end:
        for c in _main_children_windows(win):
            try:
                if int(c.handle) in old:            # 上一次没关掉的旧框，不认
                    continue
                if c.window_text() in ("Select File", "打开", "Open") or c.class_name() == "#32770":
                    dlg = c
                    break
            except Exception:
                continue
        if dlg:
            break
        time.sleep(0.4)
    if dlg is None:
        raise RuntimeError(_t("点了 Select file 但没等到文件对话框",
                                 "Clicked Select file but no file dialog appeared"))

    # 「打开」对话框是原生 Win32 的（#32770），UIA 那套 set_edit_text 会报 COM 错，改走 win32 后端
    from pywinauto import Application
    hdlg = int(dlg.handle)
    _raise(hdlg)
    time.sleep(0.5)
    app32 = Application(backend="win32").connect(handle=hdlg, timeout=10)
    d32 = app32.window(handle=hdlg)
    edit = d32.child_window(control_id=1148, class_name="Edit")
    open_btn = d32.child_window(control_id=1, class_name="Button")

    filled = False
    for attempt in (0, 1):
        try:
            edit.set_edit_text(str(path) if attempt == 0 else target)
            time.sleep(0.4)
            try:
                open_btn.click()                    # BM_CLICK，先来软的
            except Exception:
                pass
            end = time.time() + 4
            while time.time() < end:
                if not d32.exists():
                    filled = True
                    break
                time.sleep(0.25)
            if not filled:
                _u().PostMessageW(hdlg, 0x0100, 0x0D, 0)   # 回车＝默认按钮「打开」
                _u().PostMessageW(hdlg, 0x0101, 0x0D, 0)
                end = time.time() + 4
                while time.time() < end:
                    if not d32.exists():
                        filled = True
                        break
                    time.sleep(0.25)
            if not filled:
                open_btn.click_input()              # 还不行就真实点一下
                end = time.time() + 4
                while time.time() < end:
                    if not d32.exists():
                        filled = True
                        break
                    time.sleep(0.25)
            if filled:
                break
        except Exception as exc:
            log(f"  填路径第 {attempt + 1} 次没成：{type(exc).__name__}: {exc}")
    if not filled:
        if d32.exists():
            raise RuntimeError(_t("文件对话框填不进路径", "Could not type the path into the file dialog"))
        filled = True
    time.sleep(1.0)

    # 等表格里出现这一行
    tbl = _find(win, "centralwidget.tableView", "Table")
    end = time.time() + 12
    seen = False
    while time.time() < end:
        try:
            texts = [c.window_text() for c in tbl.descendants(control_type="DataItem")]
        except Exception:
            texts = []
        flat = " ".join(texts).replace("\\", "/").lower()
        if Path(path).name.lower() in flat:
            seen = True
            break
        time.sleep(0.4)
    if not seen:
        raise RuntimeError(_t(f"文件没进到列表里（{Path(path).name}）",
                                 f"The file did not reach the list ({Path(path).name})"))
    try:
        shown = _find(win, "centralwidget.lineEditSeleteFile", "Edit").window_text()
    except Exception:
        shown = target
    return Path(shown.replace("/", "\\")).name if shown else Path(path).name


# ------------------------------------------------------------------ 对外

def runZMLM88(job: dict, hex_path: Path, timeout: int = 120) -> dict:
    """华为海思这一行：开 BurnTool → 按这行的芯片定好 → 把附件加进文件列表（不点 Start burn）。"""
    global _LANG
    _LANG = "en" if str(job.get("lang") or "").lower().startswith("en") else "zh"
    STEPS.clear()
    t0 = time.time()
    chip = str(job.get("mcu") or "").strip()
    log(f"准备：芯片 {chip or '未填'} / 文件 {Path(hex_path).name}")
    try:
        exe = exe_path()
        close_toolZMLM88()
        want = norm_chipZMLM88(chip) or ""
        if want and want not in chip_tableZMLM88():
            log(f"表里写的芯片「{chip}」不在 BurnTool 芯片表里，这次按工具上次的芯片打开（要准就把表里改成 {chip}）")
            want = ""
        elif want and chip and _alnum(want) != _alnum(chip):
            log(f"表里写的是「{chip}」，按 BurnTool 的「{want}」选")
        if want:
            set_chipZMLM88(want)                     # 先写好，工具一开就是这颗（省得开着的是别的家族）
        launchZMLM88(exe)
        log(f"启动 {exe.name}")

        win = main_windowZMLM88(timeout=min(45, timeout))
        if win is None:
            raise RuntimeError(_t("BurnTool 主界面没起来", "BurnTool's main window did not come up"))

        got = ""
        if want:
            # 启动时那个「Burn Tools」选芯片框还在的话，先在它里面选好再 OK（比再走 Option 菜单稳）
            dlg = startup_dialogZMLM88(timeout=8)
            if dlg is not None:
                try:
                    got = fill_startup_dialogZMLM88(dlg, want)
                    log(f"启动对话框里已选芯片 {got or want}")
                except Exception as exc:
                    log(f"启动对话框没选成（{type(exc).__name__}: {exc}），改用 Option 菜单")
                    _hit_escape()
                again = main_windowZMLM88(timeout=20)   # 选完界面会重建，重新找主窗
                if again is not None:
                    win = again
            if _alnum(got) != _alnum(want):
                try:
                    got = switch_chipZMLM88(win, want)  # Option → Change chip → 选芯片 → OK
                    log(f"Option → Change chip 已切到 {got or want}")
                    again = main_windowZMLM88(timeout=20)
                    if again is not None:
                        win = again
                except Exception as exc:
                    log(f"用 Option 换芯片没成（{type(exc).__name__}: {exc}）")
                    got = current_chipZMLM88() or got
            if _alnum(got) != _alnum(want):
                log(f"注意：工具里现在是「{got or '未知'}」，不是「{want}」——请人工确认一下 Chip")
        else:
            got = current_chipZMLM88()
            log(f"这行没填芯片，按工具上次用过的「{got or '默认'}」打开")

        win.set_focus()
        name = add_fileZMLM88(win, Path(hex_path))
        log(f"已把 {name} 加进文件列表")

        try:
            _find(win, "centralwidget.btnStartBurn", "Button")
            has_start = True
        except Exception:
            has_start = False
        hint = "到工具里点 Start burn 开始烧" if has_start else "到工具里点 Connect / Multiple burn 开始烧"
        _raise(int(win.handle))
        chip_note = f"芯片 {got}" if got else "芯片沿用上次"
        if want and _alnum(got) != _alnum(want):
            chip_note = f"芯片没切成功（工具里是 {got or '未知'}，要的是 {want}），请在工具里手选一下"
        return {"status": "ok", "elapsed": time.time() - t0,
                "message": f"华为海思烧录工具已打开（{chip_note}）；"
                           f"文件列表第 1 行：{name}（{hint}）",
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
    ap = argparse.ArgumentParser(description="华为海思 BurnTool 体检")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--chip", default="")
    ap.add_argument("--file", default="")
    a = ap.parse_args()
    if a.probe:
        print("工具：", exe_path())
        print("芯片表：")
        for n, i in sorted(chip_tableZMLM88().items(), key=lambda kv: kv[1]):
            print(f"  {i:>3}  {n}")
        print("当前芯片：", current_chipZMLM88())
        close_toolZMLM88()
        launchZMLM88()
        dlg = startup_dialogZMLM88()
        print("启动对话框：", dlg)
        if dlg is not None:
            print("  选中：", fill_startup_dialogZMLM88(dlg, a.chip))
            win = main_windowZMLM88()
            print("主窗：", win)
            if win is not None and a.file:
                print("  加文件：", add_fileZMLM88(win, Path(a.file)))
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())