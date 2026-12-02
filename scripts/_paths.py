# -*- coding: utf-8 -*-
"""
_paths.py - 工作区与教训库路径的单一源（2026-10-23 迁移后新增）

历史背景：原各脚本将 WORKSPACE 硬编码为 `~/.openclaw/workspace`，属 openclaw 遗留目录。
迁移后统一由本模块解析，优先级：
  1. 环境变量 REFLECTION_WORKSPACE / OPENCLAW_WORKSPACE（显式指定，最高优先）
  2. `~/.workbuddy`（WorkBuddy 原生，且其中已存在教训库时）
  3. `~/.openclaw/workspace`（遗留目录，且其中存在教训库时——兼容回退）
  4. `~/.workbuddy`（默认落点，库不存在时由 learnings.py 自动建库建表）

教训库相对路径统一为：learning/pipeline/learning/memory_tree/chunks.db
"""
from __future__ import annotations

import os
from pathlib import Path

DB_REL = Path("learning") / "pipeline" / "learning" / "memory_tree" / "chunks.db"


def resolve_workspace() -> Path:
    for key in ("REFLECTION_WORKSPACE", "OPENCLAW_WORKSPACE"):
        env = os.environ.get(key)
        if env:
            return Path(env).expanduser().resolve()

    wb = Path.home() / ".workbuddy"
    legacy = Path.home() / ".openclaw" / "workspace"

    if (wb / DB_REL).exists():
        return wb
    if (legacy / DB_REL).exists():
        return legacy
    return wb


WORKSPACE = resolve_workspace()
DB_PATH = WORKSPACE / DB_REL
LOG_DIR = WORKSPACE / "logs"


def resolve_identity_dir() -> Path:
    """身份文件（SOUL.md / MEMORY.md / AGENT 规则）所在目录。

    优先 WorkBuddy 个人目录 `~/.workbuddy/user-*-personal/`（取 SOUL.md 最新修改者），
    其次遗留 `~/.openclaw/workspace`，最后回落到 WORKSPACE。
    """
    env = os.environ.get("REFLECTION_IDENTITY_DIR")
    if env:
        return Path(env).expanduser().resolve()

    candidates = [
        p for p in (Path.home() / ".workbuddy").glob("user-*-personal")
        if (p / "SOUL.md").exists()
    ]
    if candidates:
        candidates.sort(key=lambda p: (p / "SOUL.md").stat().st_mtime, reverse=True)
        return candidates[0]

    legacy = Path.home() / ".openclaw" / "workspace"
    if (legacy / "SOUL.md").exists():
        return legacy
    return WORKSPACE


IDENTITY_DIR = resolve_identity_dir()
SOUL_PATH = IDENTITY_DIR / "SOUL.md"
