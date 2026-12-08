# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · app/env.py
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE):
#   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
# ---------------------------------------------------------------------------
"""项目根 .env 的极简读取：KEY=VALUE，# 开头是注释，已存在的环境变量不覆盖。

导入本模块就会读一次，所以 app.main / app.flasher / app.serve 谁先被导入都能拿到配置。

环境变量前缀是 ZMLM88_。旧版本的 .env 用的是 SEEKCO_*，这里做了两层兼容：
  1. 旧名自动映射成新名（旧 .env 不改也能跑）；
  2. 首次加载时顺手把 .env 里的 SEEKCO_* 键改写成 ZMLM88_*，并留一份 .env.bak。
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"

PREFIX = "ZMLM88_"
LEGACY_PREFIX = "SEEKCO_"

# ---------------------------------------------------------------- 作者指纹
# 作品标识：随便抄走源码、改掉界面，这串指纹也对不上——它由源码内容本身算出来。
AUTHOR = "zmlm88"
AUTHOR_MAIL = "zmlm88@126.com"
PROJECT = "ModuleChipFirmwareVersionFlashingAssistant"
_SALT = "zmlm88/fwflash/1979-0826"      # 指纹盐，改动它会让所有构建指纹失效
_BUILD_CACHE: str | None = None


def build_id() -> str:
    """本份源码的构建指纹（12 位十六进制）。

    算法：把 app/ 下源码与静态资源按相对路径排序，逐个喂进 sha256，末尾再拌盐。
    改一个字节指纹就变，所以它能当「这份是不是原版」的证据：原版指纹记在
    作者本机的存档里，跟源码哈希一起存证。
    """
    global _BUILD_CACHE
    if _BUILD_CACHE:
        return _BUILD_CACHE
    h = hashlib.sha256()
    h.update(f"{PROJECT}|{_SALT}|".encode())
    targets: list[Path] = []
    for pattern in ("app/*.py", "app/static/*"):
        targets.extend(sorted(ROOT.glob(pattern)))
    for p in targets:
        if not p.is_file():
            continue
        h.update(p.relative_to(ROOT).as_posix().encode())
        h.update(hashlib.sha256(p.read_bytes()).digest())
    _BUILD_CACHE = h.hexdigest()[:12]
    return _BUILD_CACHE


def signature() -> str:
    """作者签章：由「作者 + 盐 + 构建指纹」再哈希一次，写进日志与审计链。"""
    return hashlib.sha256(f"{AUTHOR}|{_SALT}|{build_id()}".encode()).hexdigest()[:16]


def fingerprint() -> str:
    """一行能看懂的来源标记，例如 `zmlm88:9f3a1c0b7d24`。"""
    return f"{AUTHOR}:{build_id()}"


def load_envZMLM88(path: Path = ENV_FILE) -> dict:
    loaded: dict[str, str] = {}
    if not path.is_file():
        return loaded
    for raw in path.read_text("utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if not key:
            continue
        loaded[key] = val
        os.environ.setdefault(key, val)
    return loaded


def alias_legacy_env() -> None:
    """SEEKCO_XXX -> ZMLM88_XXX，新名已存在时不覆盖。"""
    for key, val in list(os.environ.items()):
        if key.startswith(LEGACY_PREFIX):
            os.environ.setdefault(PREFIX + key[len(LEGACY_PREFIX):], val)


def migrate_env_file(path: Path = ENV_FILE) -> bool:
    """把 .env 里行首的 SEEKCO_ 键改写成 ZMLM88_，改之前留 .env.bak。返回是否改过。"""
    if not path.is_file():
        return False
    text = path.read_text("utf-8", errors="replace")
    if LEGACY_PREFIX not in text:
        return False
    new_text = re.sub(r"(?m)^(\s*)" + LEGACY_PREFIX, r"\g<1>" + PREFIX, text)
    if new_text == text:
        return False
    backup = path.with_name(path.name + ".bak")
    try:
        if not backup.exists():
            backup.write_text(text, encoding="utf-8")
        path.write_text(new_text, encoding="utf-8")
    except OSError:
        return False
    return True


load_envZMLM88()
alias_legacy_env()
migrate_env_file()