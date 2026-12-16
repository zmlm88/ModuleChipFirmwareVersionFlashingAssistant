# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/espflash.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# ---------------------------------------------------------------------------
"""乐鑫（ESP）烧录工具自动化 —— 网页点「注入到编程器」时，乐鑫品类走这条分支。

工具是 Espressif 官方的 flash_download_tool（本仓库 sdk\\flash_download_tool\\ 里那份）。
这一步只做「打开工具 → 选好芯片 → 把这一行的烧录文件加进第一个下载行并勾上」，
**不点 START**，跟海思/STM32 那几路「只填好、不写设备」的规矩一致，写不写由人决定。

为什么不用 pywinauto：这个工具是老式 MFC 程序，控件都是原生 Win32，
直接 SendMessage（WM_SETTEXT / BM_CLICK / CB_SETCURSEL）比 UIA 稳得多，
也不需要窗口在前台。

命令行体检（本机有工具就能跑）：

    .venv\\Scripts\\python -m app.espflash --probe                 # 看窗口和控件结构
    .venv\\Scripts\\python -m app.espflash --probe --chip ESP32-S3  # 顺便看芯片下拉里有没有这个型号
"""

from __future__ import annotations

import ctypes
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

from .env import ROOT

# 本次任务要哪种语言：runZMLM88 入口按 job["lang"] 设一次（任务是串行的，模块级变量够用）
_LANG = "zh"


def _t(zh: str, en: str) -> str:
    """按本次任务语言挑一条文案：英文界面只出英文，中文界面只出中文。"""
    return en if _LANG == "en" else zh

ESP_TOOL_DIR = ROOT / "sdk" / "flash_download_tool"
ESP_EXE_NAME = "flash_download_tool.exe"                 # install.bat 装完会把带版本号的名字改成这个
ESP_EXE_NAME_OLD = "flash_download_tool_3.9.11.exe"      # zip 里原来的名字，老装法兼容


def _default_exe() -> str:
    """乐鑫工具 exe：网页「烧录程序」里登记的优先，其次 .env，
    再认 sdk\\flash_download_tool\\flash_download_tool.exe，退到老名字
    flash_download_tool_3.9.11.exe；都没有就把新名字报出去（报错信息更好读）。"""
    try:
        from . import toolsdb
        hit = toolsdb.resolve_path(driver="esp")     # data\tools.db 里网页登记的那条
        if hit:
            return str(hit)
    except Exception:
        pass
    env = os.getenv("ZMLM88_ESP_TOOL_EXE") or ""
    if env:
        return env
    for name in (ESP_EXE_NAME, ESP_EXE_NAME_OLD):
        p = ESP_TOOL_DIR / name
        if p.is_file():
            return str(p)
    return str(ESP_TOOL_DIR / ESP_EXE_NAME)


DEFAULT_EXE = _default_exe()

# 工具启动对话框里 ChipType 下拉的候选（与网页乐鑫段「芯片」下拉一一对应）
ESP_CHIPS = ("ESP8266", "ESP32", "ESP32-S2", "ESP32-S3", "ESP32-C2", "ESP32-C3",
             "ESP32-C5", "ESP32-C6", "ESP32-C61", "ESP32-H2", "ESP32-P4", "ESP32-S31")

MAIN_TITLE_KEY = "FLASH DOWNLOAD TOOL"

# ---- 消息常量
WM_SETTEXT = 0x000C
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
WM_COMMAND = 0x0111
BM_CLICK = 0x00F5
BM_GETCHECK = 0x00F0
CB_GETCOUNT = 0x0146
CB_GETCURSEL = 0x0147
CB_GETLBTEXT = 0x0148
CB_GETLBTEXTLEN = 0x0149
CB_SETCURSEL = 0x014E
CBN_SELCHANGE = 1
GWL_STYLE = -16
BS_TYPEMASK = 0x000F

_U = None
_PIDS: set[int] = set()          # 认下来属于这个工具的进程，用来清提示框 / 关窗口


def _u():
    global _U
    if _U is None:
        _U = ctypes.WinDLL("user32", use_last_error=True)
        # 64 位下 lParam 必须按指针宽度声明，否则 WM_GETTEXT/CB_GETLBTEXT 传缓冲地址会 OverflowError
        _U.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        _U.SendMessageW.restype = ctypes.c_ssize_t
        _U.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        _U.GetWindowLongW.restype = ctypes.c_long
    return _U


def log(msg: str) -> None:
    print(time.strftime("[%H:%M:%S] ") + msg, flush=True)


# ------------------------------------------------------------------ 判定 / 型号

def is_esp(mcu: str = "", group: str = "") -> bool:
    """这一行是不是乐鑫。芯片写着 ESP… 就算；品类名里有「乐鑫」或 Espressif 也算。"""
    key = (mcu or "").strip().upper()
    if key.startswith("ESP"):
        return True
    g = (group or "").lower()
    return "乐鑫" in g or "espressif" in g


def normalize_chip(mcu: str) -> str:
    """把网页上写的型号收敛成工具 ChipType 的写法：esp32s3 / ESP32_S3 → ESP32-S3。"""
    key = re.sub(r"[\s_\-]", "", (mcu or "").upper())
    if not key:
        return ""
    for c in ESP_CHIPS:                        # 完全一致优先
        if key == c.replace("-", ""):
            return c
    for c in sorted(ESP_CHIPS, key=len, reverse=True):   # 再按前缀（ESP32-C3FN4 → ESP32-C3）
        if key.startswith(c.replace("-", "")):
            return c
    return (mcu or "").strip().upper()


# ------------------------------------------------------------------ Win32 小工具

def _text(h) -> str:
    u = _u()
    n = u.GetWindowTextLengthW(h) + 1
    b = ctypes.create_unicode_buffer(n)
    u.GetWindowTextW(h, b, n)
    return b.value


def _cls(h) -> str:
    b = ctypes.create_unicode_buffer(256)
    _u().GetClassNameW(h, b, 256)
    return b.value


def _rect(h):
    r = wintypes.RECT()
    _u().GetWindowRect(h, ctypes.byref(r))
    return (r.left, r.top, r.right - r.left, r.bottom - r.top)


def _pid(h) -> int:
    p = wintypes.DWORD()
    _u().GetWindowThreadProcessId(h, ctypes.byref(p))
    return p.value


def _ctrl_id(h) -> int:
    return _u().GetDlgCtrlID(h)


def _visible(h) -> bool:
    return bool(_u().IsWindowVisible(h))


def _styleZMLM88(h) -> int:
    return _u().GetWindowLongW(h, GWL_STYLE) & 0xFFFFFFFF


def _titled(h, key: str) -> bool:
    return key in (_text(h) or "").upper()


def _tops(key: str = "") -> list:
    """所有顶层窗口（可按标题过滤）。"""
    out = []
    CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _l):
        if not key or _titled(h, key):
            out.append(h)
        return True

    _u().EnumWindows(CB(cb), 0)
    return out


def _children(h) -> list:
    out = []
    CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(c, _l):
        out.append(c)
        return True

    _u().EnumChildWindows(h, CB(cb), 0)
    return out


def _send(h, msg, w=0, l=0):
    return _u().SendMessageW(h, msg, w, l)


def _pixels(h) -> list[tuple[int, int, int]]:
    """读控件自己画的那点像素（走窗口 DC，不经过屏幕，被别的窗口挡着也能读）。"""
    u = _u()
    gdi = ctypes.WinDLL("gdi32")
    x, y, w, hh = _rect(h)
    w = max(w, 1); hh = max(hh, 1)
    hdc = u.GetWindowDC(h)
    mdc = gdi.CreateCompatibleDC(hdc)
    bmp = gdi.CreateCompatibleBitmap(hdc, w, hh)
    gdi.SelectObject(mdc, bmp)
    gdi.BitBlt(mdc, 0, 0, w, hh, hdc, 0, 0, 0x00CC0020)

    class BMI(ctypes.Structure):
        _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
                    ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
                    ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                    ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                    ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                    ("biClrImportant", ctypes.c_uint32)]
    bi = BMI(); bi.biSize = ctypes.sizeof(BMI); bi.biWidth = w; bi.biHeight = -hh
    bi.biPlanes = 1; bi.biBitCount = 24
    buf = ctypes.create_string_buffer(w * hh * 3)
    gdi.GetDIBits(mdc, bmp, 0, hh, buf, ctypes.byref(bi), 0)
    gdi.DeleteObject(bmp); gdi.DeleteDC(mdc); u.ReleaseDC(h, hdc)
    raw = buf.raw
    return [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, len(raw), 3)]


def _box_on(h) -> bool:
    """自绘勾选框里有没有那个蓝色对勾。BM_GETCHECK 恒为 0，只能看颜色。"""
    blue = [1 for (b, g, r) in _pixels(h) if b > r + 40 and b > 90]
    return len(blue) >= 8


def _real_click(h) -> None:
    """真鼠标点一下（有些自绘控件只认真实鼠标事件）。点完把鼠标放回原处。"""
    u = _u()
    x, y, w, hh = _rect(h)
    pt = wintypes.POINT()
    u.GetCursorPos(ctypes.byref(pt))
    try:
        u.SetCursorPos(x + w // 2, y + hh // 2)
        time.sleep(0.12)
        u.mouse_event(0x0002, 0, 0, 0, 0)      # LEFTDOWN
        time.sleep(0.06)
        u.mouse_event(0x0004, 0, 0, 0, 0)      # LEFTUP
        time.sleep(0.45)
    finally:
        u.SetCursorPos(pt.x, pt.y)


def _get_text(h) -> str:
    n = _send(h, WM_GETTEXTLENGTH, 0, 0) + 2
    buf = ctypes.create_unicode_buffer(int(n))
    _send(h, WM_GETTEXT, int(n), ctypes.cast(buf, ctypes.c_void_p).value)
    return buf.value


def _set_text(h, s: str) -> str:
    buf = ctypes.create_unicode_buffer(str(s))
    _send(h, WM_SETTEXT, 0, ctypes.cast(buf, ctypes.c_void_p).value)
    return _get_text(h)


def _combo_items(h) -> list[str]:
    n = _send(h, CB_GETCOUNT, 0, 0)
    out = []
    for i in range(max(0, min(int(n or 0), 200))):
        ln = _send(h, CB_GETLBTEXTLEN, i, 0)
        if ln is None or ln < 0:
            continue
        buf = ctypes.create_unicode_buffer(int(ln) + 2)
        _send(h, CB_GETLBTEXT, i, ctypes.cast(buf, ctypes.c_void_p).value)
        out.append(buf.value)
    return out


def _combo_cur_text(h) -> str:
    i = _send(h, CB_GETCURSEL, 0, 0)
    if i is None or i < 0:
        return ""
    ln = _send(h, CB_GETLBTEXTLEN, i, 0)
    if ln is None or ln < 0:
        return ""
    buf = ctypes.create_unicode_buffer(int(ln) + 2)
    _send(h, CB_GETLBTEXT, i, ctypes.cast(buf, ctypes.c_void_p).value)
    return buf.value


def _combo_select(h, want: str) -> bool:
    """按文本选中下拉项，并通知父窗口（不然 MFC 不知道自己变了）。"""
    want_u = want.strip().upper()
    items = _combo_items(h)
    hit = None
    for i, it in enumerate(items):
        if it.strip().upper() == want_u:
            hit = i
            break
    if hit is None:
        for i, it in enumerate(items):
            if it.strip().upper().startswith(want_u):
                hit = i
                break
    if hit is None:
        return False
    _send(h, CB_SETCURSEL, hit, 0)
    par = _u().GetParent(h)
    if par:
        _send(par, WM_COMMAND, (CBN_SELCHANGE << 16) | (_ctrl_id(h) & 0xFFFF), h)
    return _combo_cur_text(h).strip().upper() == items[hit].strip().upper()


# ------------------------------------------------------------------ 进程

def exe_path() -> Path:
    p = Path(DEFAULT_EXE)
    if not p.is_file():
        raise RuntimeError(_t(
            f"乐鑫烧录工具不在：{p}\n（应该在项目的 sdk\\flash_download_tool\\ 下；"
            f"换过位置就在 .env 里用 ZMLM88_ESP_TOOL_EXE 指过去）",
            f"Espressif flash tool not found: {p}\n(It should be under sdk\\flash_download_tool\\. "
            f"If you moved it, point ZMLM88_ESP_TOOL_EXE at it in .env.)"))
    return p


def pids_of_tool() -> list[int]:
    """工具窗口所属的进程（启动器可能另起子进程，所以按窗口认，不只看启动的 pid）。"""
    pids = set(p for p in _PIDS if _alive(p))
    for h in _tops(MAIN_TITLE_KEY):
        pids.add(_pid(h))
    for h in _tops():
        if _visible(h) and _startup_like(h):
            pids.add(_pid(h))
    return sorted(p for p in pids if p)


def _alive(pid: int) -> bool:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    h = k32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    k32.CloseHandle(h)
    return True


def _image_names() -> list[str]:
    names = set()
    for p in (DEFAULT_EXE, os.getenv("ZMLM88_ESP_TOOL_EXE") or ""):
        if p:
            names.add(Path(p).name)
    return sorted(n for n in names if n.lower().endswith(".exe"))


def close_toolZMLM88(timeout: int = 15) -> None:
    """关掉所有已开的工具（换芯片必须重开，工具一芯片一进程）。

    光按窗口找不够：上次要是被强杀 / 窗口还没建出来，窗口层面看不到但进程还在，
    再点注入就会多开一个。所以最后再按进程名清一遍，保证「先关干净再开新的」。
    """
    pids = pids_of_tool()
    if pids:
        log(f"关掉已开的乐鑫烧录工具（{len(pids)} 个进程）")
        for p in pids:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p)], capture_output=True, text=True)
    for name in _image_names():
        r = subprocess.run(["taskkill", "/F", "/T", "/IM", name], capture_output=True, text=True)
        if r.returncode == 0:
            log("清掉残留的 " + name)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not pids_of_tool():
            break
        time.sleep(0.3)
    _PIDS.clear()


def main_windowZMLM88():
    """主窗口。注意：这个工具的标题固定写着 «ESP8266 FLASH DOWNLOAD TOOL V3.9.11»，
    就算 ChipType 选了 ESP32-S2 也不会变 —— 所以标题里认不出芯片，芯片只能靠我们选对话框。
    """
    for h in _tops(MAIN_TITLE_KEY):
        if _visible(h):
            _PIDS.add(_pid(h))
            return h
    return None


def _click(h) -> None:
    """按一下控件。自绘的勾选框不认 BM_CLICK，必须发真实的按下/抬起消息。"""
    x, y, w, hh = _rect(h)
    lp = ((max(2, hh // 2)) << 16) | max(2, w // 2)
    _send(h, 0x0201, 1, lp)          # WM_LBUTTONDOWN
    time.sleep(0.08)
    _send(h, 0x0202, 0, lp)          # WM_LBUTTONUP
    time.sleep(0.25)


def _check_box(h) -> bool:
    """把下载行前面的勾选框勾上 —— 而且确认它真的勾上了。

    消息式点击有时候不生效（工具刚被摆到前景、控件还没重画时最明显），
    所以先发消息、看一眼颜色；没出现蓝色对勾就补一次真实鼠标点击。
    返回最终到底有没有勾上（自绘控件读不到状态位，只能看像素）。
    """
    if _box_on(h):
        return True
    _click(h)
    time.sleep(0.2)
    if _box_on(h):
        return True
    _real_click(h)
    return _box_on(h)


def _show(h) -> None:
    """工具窗口常常是最小化的（GetWindowRect 报 -32000）：唤醒、摆好、并压到浏览器前面。

    注意：服务是后台进程，Windows 默认不许后台进程「抢前台」（用户正在浏览器里打字时更是这样），
    所以 SetForegroundWindow 经常被静默忽略 —— 工具确实弹出来了，但还留在浏览器后面。
    这里三步走：先 HWND_TOPMOST 抬到最上层；仍抢不到焦点就把本线程接到当前前台线程的输入队列上重试；
    最后取消置顶（保持普通窗口层次，只是已经站在最前）。
    """
    try:
        u = _u()
        SW_RESTORE = 9
        u.ShowWindow(h, SW_RESTORE)
        x, y, w, hh = _rect(h)
        sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
        # 默认那点宽度会把「地址」那一列挤到窗外，顺手摆成看得全的尺寸
        want_w = min(900, max(560, sw - 120))
        want_h = min(820, max(600, sh - 120))
        if w < 700 or hh < 700 or x < 0 or y < 0 or x + w > sw or y + hh > sh:
            u.SetWindowPos(h, 0, 40, 30, want_w, want_h, 0x0004)   # SWP_SHOWWINDOW
        u.ShowWindow(h, SW_RESTORE)
        _raise(h)
        time.sleep(0.5)
    except Exception:
        pass


def _raise(h) -> bool:
    """把窗口压到所有窗口最前面、并抢到焦点，返回是不是真抢到了。"""
    u = _u()
    try:
        u.SetWindowPos(h, -1, 0, 0, 0, 0, 0x0001 | 0x0002)     # HWND_TOPMOST，位置尺寸不动
        u.BringWindowToTop(h)
        u.SetForegroundWindow(h)
        if u.GetForegroundWindow() == h:
            u.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0001 | 0x0002)  # HWND_NOTOPMOST
            return True

        # 被前台锁挡住：把本线程接到「当前前台线程」的输入队列上再试一次
        fg = u.GetForegroundWindow()
        tid_fg = u.GetWindowThreadProcessId(fg, None) if fg else 0
        tid_win = u.GetWindowThreadProcessId(h, None)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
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
        u.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0001 | 0x0002)      # 撤掉置顶
        if ok:
            return True
        u.FlashWindow(h, True)                                  # 还抢不到就闪任务栏
        return False
    except Exception:
        try:
            _u().SetWindowPos(h, -2, 0, 0, 0, 0, 0x0001 | 0x0002)
        except Exception:
            pass
        return False


def _startup_like(h) -> bool:
    """启动对话框的样子：小窗，里面有两三个下拉 + 一个 OK（wxWidgets 做的，类名是 wxWindowNR，不是 #32770）。"""
    if MAIN_TITLE_KEY in (_text(h) or "").upper():
        return False
    combos = 0
    has_ok = False
    for c in _children(h):
        k = _cls(c)
        if k == "ComboBox":
            combos += 1
        elif k == "Button" and _get_text(c).strip().upper() in ("OK", "确定"):
            has_ok = True
    return combos >= 2 and has_ok


def startup_dialogZMLM88():
    """启动时那个「ChipType / WorkMode / LoadMode → OK」小窗。"""
    for h in _tops():
        if not _visible(h):
            continue
        if _startup_like(h):
            _PIDS.add(_pid(h))
            return h
    return None


def _dismiss_message_boxes() -> int:
    """点掉工具弹的小提示（不属于主界面、也不是启动对话框、只有按钮没有下拉的小窗）。"""
    n = 0
    tool_pids = set(pids_of_tool())
    for h in _tops():
        if not _visible(h) or _pid(h) not in tool_pids:
            continue
        if MAIN_TITLE_KEY in (_text(h) or "").upper():
            continue
        kids = _children(h)
        if any(_cls(c) == "ComboBox" for c in kids):
            continue
        btns = [c for c in kids if _cls(c) == "Button"]
        if not btns:
            continue
        for c in btns:
            if _get_text(c).strip().upper() in ("OK", "确定", "是", "YES"):
                _send(c, BM_CLICK, 0, 0)
                n += 1
                break
    if n:
        log(f"点掉了 {n} 个提示框")
    return n


STDERR_LOG = Path(os.getenv("TEMP") or ROOT) / "zmlm88_esp_flash_tool.log"

# 工具会把这些文件里的「上一行用过的路径」按 GBK 写盘，下次启动却按 UTF-8 读：
# 只要上次填的是中文文件名（分集水器.hex 这种），再开会抛 UnicodeDecodeError，
# 主界面根本不出来 —— 表现就是「启动对话框点 OK 没反应、窗口一直不出现」。
CONF_NAMES = ("spi_download.conf", "hspi_download.conf")


def clean_broken_configsZMLM88(exe: Path | None = None) -> list[str]:
    """启动前把工具写坏的配置挪走（非 UTF-8 的才动，正常的配置保留）。

    [ZMLM88 独有实现 #6] 开前自愈：乐鑫工具按 GBK 存过带中文路径的 *download.conf 后，
    自己再按 UTF-8 读就崩（主界面干脆不出来）。这里只把解不出来的那几份挪成 .bad-*，
    别人的正常配置一根头发都不动。
    """
    root = Path(exe or DEFAULT_EXE).parent / "configure"
    moved: list[str] = []
    if not root.is_dir():
        return moved
    for d in root.iterdir():
        if not d.is_dir():
            continue
        for name in CONF_NAMES:
            f = d / name
            if not f.is_file():
                continue
            try:
                f.read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                bak = f.with_suffix(f".bad-{time.strftime('%Y%m%d-%H%M%S')}.conf")
                try:
                    f.replace(bak)
                    moved.append(str(f.relative_to(root)))
                except OSError:
                    pass
    if moved:
        log("清掉工具写坏的上次配置：" + "、".join(moved))
    return moved


def launchZMLM88(exe: Path) -> None:
    log("启动乐鑫烧录工具：" + str(exe))
    # stdout 丢掉；stderr 落文件 —— 工具崩在 Python 层时会把 traceback 打在这里，出问题好查。
    # 注意不能把调用方的管道句柄继承过去：常驻 GUI 会把管道一直占住（表现为「执行卡住」）。
    try:
        err = open(STDERR_LOG, "wb")
    except OSError:
        err = subprocess.DEVNULL
    p = subprocess.Popen([str(exe)], cwd=str(exe.parent),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=err, close_fds=True)
    _PIDS.add(p.pid)


def stderr_tail(limit: int = 400) -> str:
    try:
        raw = STDERR_LOG.read_bytes()
    except OSError:
        return ""
    return raw.decode("utf-8", "replace").strip()[-limit:]


# ------------------------------------------------------------------ 选芯片

def fill_startup_dialogZMLM88(dlg, chip: str) -> str:
    """在启动对话框里把 ChipType 选成目标型号（WorkMode=Develop、LoadMode=UART 保持默认）。"""
    combos = [c for c in _children(dlg) if _cls(c) == "ComboBox"]
    combos.sort(key=lambda c: (_rect(c)[1], _rect(c)[0]))
    if not combos:
        raise RuntimeError(_t("启动对话框里没找到下拉框（工具版本变了？）",
                                 "No drop-down in the start dialog (tool version changed?)"))

    chip_combo = None
    work_combo = None
    load_combo = None
    for c in combos:
        items = [x.strip().upper() for x in _combo_items(c)]
        if chip_combo is None and any(i.replace("-", "") in [e.replace("-", "") for e in ESP_CHIPS] for i in items):
            chip_combo = c
        elif work_combo is None and any(i in ("DEVELOP", "RELEASE") for i in items):
            work_combo = c
        elif load_combo is None and any(i in ("UART", "SPI") for i in items):
            load_combo = c
    if chip_combo is None:
        raise RuntimeError(_t("启动对话框里没认出芯片下拉框（里面没有 ESP 系列型号）",
                                 "The start dialog's chip drop-down has no ESP family entry"))

    msgs = []
    if chip:
        if _combo_cur_text(chip_combo).strip().upper() == chip.upper():
            msgs.append(f"芯片已是 {chip}")
        elif _combo_select(chip_combo, chip):
            msgs.append(f"芯片选成 {_combo_cur_text(chip_combo).strip()}")
        else:
            have = "、".join(_combo_items(chip_combo))[:300]
            raise RuntimeError(_t(f"工具里没有型号 {chip}，它的候选是：{have}",
                                 f"The tool has no chip model {chip}; available: {have}"))
    if work_combo is not None and _combo_cur_text(work_combo).strip().upper() != "DEVELOP":
        if _combo_select(work_combo, "Develop"):
            msgs.append("WorkMode=Develop")
    if load_combo is not None and _combo_cur_text(load_combo).strip().upper() != "UART":
        if _combo_select(load_combo, "UART"):
            msgs.append("LoadMode=UART")

    ok = None
    for c in _children(dlg):
        if _cls(c) != "Button":
            continue
        t = _get_text(c).strip().upper()
        if t in ("OK", "确定"):
            ok = c
            break
    if ok is None:
        for c in _children(dlg):
            if _cls(c) == "Button" and _ctrl_id(c) == 1:
                ok = c
                break
    if ok is None:
        raise RuntimeError(_t("启动对话框里找不到 OK 按钮", "No OK button in the start dialog"))
    if _press_ok(dlg, ok):
        msgs.append("已点 OK")
    else:
        raise RuntimeError(_t("点了 OK 但启动对话框没关（工具可能自己崩了，见 zmlm88_esp_flash_tool.log）",
                                 "Clicked OK but the start dialog stayed open (the tool may have crashed — see zmlm88_esp_flash_tool.log)"))
    return "；".join(msgs)


def _press_ok(dlg, ok) -> bool:
    """点 OK。多数情况 BM_CLICK 就够；个别时候它不理，补一次真实鼠标点击。"""
    _send(ok, BM_CLICK, 0, 0)
    for _ in range(4):
        time.sleep(0.25)
        if not _visible(dlg):
            return True
    try:
        _u().mouse_event               # noqa: B018 —— 确认这个 API 在
        _u().SetWindowPos(dlg, -1, 0, 0, 0, 0, 0x0001 | 0x0002)   # HWND_TOP，尺寸位置不动
        _u().BringWindowToTop(dlg)
        _u().SetForegroundWindow(dlg)
        time.sleep(0.3)
        x, y, w, hh = _rect(ok)
        _u().SetCursorPos(int(x + w / 2), int(y + hh / 2))
        time.sleep(0.2)
        _u().mouse_event(0x0002, 0, 0, 0, 0)      # 左键按下
        time.sleep(0.08)
        _u().mouse_event(0x0004, 0, 0, 0, 0)      # 左键抬起
        time.sleep(0.6)
        return not _visible(dlg)
    except Exception:
        return False


def wait_mainZMLM88(chip: str, timeout: int = 60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        _dismiss_message_boxes()
        w = main_windowZMLM88()
        if w is not None and _rows(w):
            _show(w)
            return w
        dlg = startup_dialogZMLM88()
        if dlg is not None:
            log(" " + fill_startup_dialogZMLM88(dlg, chip))
        time.sleep(0.6)
    why = stderr_tail() or ""
    if "UnicodeDecodeError" in why:
        why = ("\n工具上次存下来的配置是 GBK 写的（里面有中文路径），它自己按 UTF-8 读就崩了；"
               "启动前会把这几个坏配置挪走，若还这样就把 "
               "sdk\\flash_download_tool\\configure\\ 下各型号目录里的 *download.conf 删掉再试。")
    elif why:
        why = "\n工具报错：" + why.splitlines()[-1][:200]
    raise RuntimeError(_t(f"等了 {timeout}s 没等到乐鑫工具主界面（{chip or '任意型号'}）{why}",
                                 f"Waited {timeout}s but the Espressif tool's main window never appeared ({chip or 'any model'}){why}"))


# ------------------------------------------------------------------ 主界面：加文件

PATH_PLACEHOLDER = "set firmware path"


def _download_panel(win):
    """主界面里真正放下载行的那块面板（wx 里叫 EspDownloadPanel）。

    同一个主窗口里还有 chipInfoDump 那些页，控件是存在的、坐标也混在一起，
    不限定面板就会把「Read Flash」那几行当成下载行。
    """
    for c in _children(win):
        try:
            if (_text(c) or "").strip() == "EspDownloadPanel":
                return c
        except Exception:
            continue
    return win


def _rows(win) -> list[dict]:
    """读下载行：路径框 + 「…」按钮 + 地址框 + 左边的小勾选框。按从上到下排。

    实测结构（flash_download_tool 3.9.11）：
        路径框 Edit 247×23，初始文字是占位符 "set firmware path"
        「…」Button 24×23
        地址框 Edit 66×21，如 0x7e000
        "@" Static
        勾选框 Button 16×13、无文字、BS_CHECKBOX（不是自动勾选，勾没勾上只能看界面）
    """
    panel = _download_panel(win)
    kids = _children(panel)
    paths = []
    for c in kids:
        if _cls(c) != "Edit":
            continue
        st = _styleZMLM88(c)
        if st & 0x4:                      # ES_MULTILINE：那是日志框
            continue
        x, y, w, h = _rect(c)
        if w < 120:                       # 地址框、Read Flash 那些窄框
            continue
        paths.append({"h": c, "y": y + h // 2, "x": x, "w": w})
    paths.sort(key=lambda p: (p["y"], p["x"]))

    rows = []
    for p in paths:
        box = None
        addr = None
        for c in kids:
            k = _cls(c)
            if k not in ("Button", "Edit"):
                continue
            x, y, w, h = _rect(c)
            if abs((y + h // 2) - p["y"]) > 10:
                continue
            if k == "Edit" and c != p["h"] and w <= 110:
                addr = c
            elif k == "Button" and not (_get_text(c) or "").strip() and w <= 24 and h <= 20:
                box = c
        rows.append({"box": box, "path": p["h"], "addr": addr, "y": p["y"]})
    return rows


def _fill_file_dialog(path: Path, pid: int, timeout: int = 12) -> bool:
    """兜底：路径框直接写不进去时，点「…」弹出的标准文件面板。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        for h in _tops():
            if _cls(h) != "#32770" or not _visible(h) or _pid(h) != pid:
                continue
            title = _text(h)
            if not any(k in title for k in ("打开", "Open", "选择")):
                continue
            kids = _children(h)
            edit = None
            for c in kids:
                if _cls(c) == "Edit" and _ctrl_id(c) in (1148, 1152):
                    edit = c
                    break
            if edit is None:
                for c in kids:
                    if _cls(c) == "Edit":
                        edit = c
                        break
            if edit is None:
                time.sleep(0.4)
                continue
            _set_text(edit, str(path))
            time.sleep(0.5)
            done = False
            for c in kids:
                if _cls(c) != "Button":
                    continue
                t = _get_text(c).strip()
                if t.startswith(("打开", "Open")) or _ctrl_id(c) == 1:
                    _send(c, BM_CLICK, 0, 0)
                    done = True
                    break
            if done:
                time.sleep(1.2)
                return True
        time.sleep(0.4)
    return False


def add_fileZMLM88(win, path: Path, row_index: int = 1) -> str:
    """把文件填进第 row_index 个下载行（默认第一行）并勾上。不点 START。"""
    rows = _rows(win)
    if not rows:
        raise RuntimeError(_t("主界面上没认出下载行（路径框/勾选框），工具版本可能变了",
                                 "Could not identify the download rows on the main window (path box / check box) — the tool version may have changed"))
    if len(rows) < row_index:
        raise RuntimeError(_t(f"主界面只认出 {len(rows)} 行，填不了第 {row_index} 行",
                                 f"Only {len(rows)} row(s) found on the main window; cannot fill row {row_index}"))
    row = rows[row_index - 1]
    want = str(path)

    got = _set_text(row["path"], want)
    _send(row["path"], 0x00B1, 0, 0)      # EM_SETSEL 0,0：别留一条选中高亮，看着像出错了
    if got.strip().lower() != want.strip().lower():
        log(f"  路径框直接写没生效（现在「{got[:40]}」），改用「…」按钮选文件")
        btn = None
        for c in _children(_download_panel(win)):
            if _cls(c) != "Button":
                continue
            if (_get_text(c) or "").strip() not in ("...", "…", "···"):
                continue
            x, y, w, h = _rect(c)
            if abs((y + h // 2) - row["y"]) <= 10:
                btn = c
                break
        if btn is None or not _fill_file_dialog(path, _pid(win)):
            raise RuntimeError(_t(f"文件路径填不进去：{want}", f"Could not type the file path: {want}"))
        got = _get_text(row["path"])

    # 勾选框是自绘的：BM_GETCHECK 永远读回 0、BM_CLICK 也不生效，按完还要看像素确认
    ticked = True
    if row["box"] is not None:
        ticked = _check_box(row["box"])
        if not ticked:
            log("  勾选框没勾上（点了两遍都没出现对勾），到工具里手动勾一下第一行")

    addr = (_get_text(row["addr"]) or "").strip() if row["addr"] else ""
    if row["addr"] is not None and not addr:
        addr = _set_text(row["addr"], "0x0").strip()     # 留空点 START 会报地址无效
    tail_note = "已勾上，点 START 开始烧" if ticked else "勾选框没勾上，请手动勾第一行"
    return (f"第 {row_index} 个下载行：{Path(want).name} @ {addr or '工具默认'}"
            f"（{tail_note}）")


# ------------------------------------------------------------------ 对外

def runZMLM88(job: dict, hex_path: Path, exe: str | None = None, timeout: int = 90) -> dict:
    """乐鑫这一行：开工具 → 选芯片 → 把附件加到第一行。返回跟 flasher 一样的结构。"""
    global _LANG
    _LANG = "en" if str(job.get("lang") or "").lower().startswith("en") else "zh"
    t0 = time.time()
    steps: list[str] = []
    chip = normalize_chip(str(job.get("mcu") or ""))
    try:
        exe_p = Path(exe or DEFAULT_EXE)
        if not exe_p.is_file():
            raise RuntimeError(_t(
                f"乐鑫烧录工具不在：{exe_p}\n（应该在项目的 sdk\\flash_download_tool\\ 下；"
                f"换过位置就在 .env 里用 ZMLM88_ESP_TOOL_EXE 指过去）",
                f"Espressif flash tool not found: {exe_p}\n(It should be under sdk\\flash_download_tool\\. "
                f"If you moved it, point ZMLM88_ESP_TOOL_EXE at it in .env.)"))

        # 标题里永远写着 ESP8266，看不出当前开的是哪个芯片 —— 所以每次都重开一份、由我们选型号
        if main_windowZMLM88() is not None:
            log("已开着一份工具，先关掉再按这一行的芯片重开")
        close_toolZMLM88()
        clean_broken_configsZMLM88(exe_p)
        launchZMLM88(exe_p)
        win = wait_mainZMLM88(chip, timeout=timeout)
        steps.append(f"工具已打开，ChipType={chip or '默认型号'}，WorkMode=Develop，LoadMode=UART")
        _dismiss_message_boxes()

        detail = add_fileZMLM88(win, Path(hex_path), 1)
        steps.append(detail)
        _raise(win)                       # 填完再抬一次：别让它又滑到浏览器后面
        time.sleep(0.2)

        return {"status": "ok", "elapsed": time.time() - t0,
                "message": f"乐鑫工具已打开（{chip or '默认型号'}）；{detail}",
                "tail": "\n".join(steps)}
    except Exception as exc:
        tail = "\n".join(steps)
        return {"status": "failed", "elapsed": time.time() - t0,
                "message": f"{type(exc).__name__}: {exc}", "tail": tail}


# ------------------------------------------------------------------ 体检

def probeZMLM88(chip: str = "") -> int:
    exe = exe_path()
    want = normalize_chip(chip)
    print("工具：", exe)
    close_toolZMLM88()
    launchZMLM88(exe)
    try:
        win = wait_mainZMLM88(want, timeout=60)
    except Exception as exc:
        print("等不到主界面：", exc)
        return 3

    print("主窗口：", repr(_text(win)), _rect(win))
    print(f"{'类':<12}{'控件ID':<8}{'位置':<26}{'文本'}")
    for c in _children(_download_panel(win)):
        k = _cls(c)
        if k not in ("Edit", "Button", "ComboBox", "Static"):
            continue
        print(f"{k:<12}{_ctrl_id(c):<8}{str(_rect(c)):<26}{(_get_text(c) or '')[:40]!r}")
    print("\n认出来的下载行：")
    for i, r in enumerate(_rows(win), 1):
        print(f"  第 {i} 行  勾选框 {r['box']}  路径框 {r['path']}  地址框 {r['addr']}"
              f"  路径={(_get_text(r['path']) or '')[:50]!r}")
    return 0


def _cli() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="乐鑫烧录工具（flash_download_tool）体检")
    ap.add_argument("--probe", action="store_true", help="看窗口与控件结构")
    ap.add_argument("--chip", default="", help="芯片型号，如 ESP32-S3")
    ap.add_argument("--file", default="", help="演练：把这个文件加进第一行")
    args = ap.parse_args()
    if args.probe or not args.file:
        return probeZMLM88(args.chip)
    job = {"mcu": args.chip, "group": "乐鑫"}
    res = runZMLM88(job, Path(args.file))
    print(res["message"])
    print(res["tail"])
    return 0 if res["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(_cli())