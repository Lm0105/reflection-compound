#!/usr/bin/env python3
"""
log_lesson.py - 复盘→经验沉淀 桥接脚本 (reflection-compound skill)

将复盘四步法的 Step4「D线·可复用教训」落地为 self-improving-compound SQLite 写入。
自动解析 workspace 根目录与 learnings.py 路径，先查重后写入，保证审计级存储。

设计原则：
- 不重复造轮子：复用 self-improving-compound 的 learnings.py + chunks.db
- 路径自解析：从本脚本位置推导 sibling skill 的 learnings.py，跨 workspace 可移植
- 确定性：subprocess 调用，不使用 LLM 打分
- 脱敏：透传 learnings.py 自带 secrets 脱敏

Usage:
  python log_lesson.py --type learning --summary "..." [--details "..."] [--pattern "tool:x"] [--area "domain:x"]
  python log_lesson.py --type correction --summary "..." --correct "..." [--pattern "exec:x"]
  python log_lesson.py --type error --summary "..." [--details "..."] [--pattern "cron:x"]
  python log_lesson.py --type feature --summary "..." [--details "..."]
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

# --- 路径解析 -------------------------------------------------------------
# 本脚本: <skills>/reflection-compound/scripts/log_lesson.py
# self-improving-compound 实际位置:
#   - <workspace>/skills/self-improving-compound/scripts/learnings.py
#   - <skills 安装根目录>/self-improving-compound/scripts/learnings.py (独立安装，极少见)
SKILL_DIR = Path(__file__).resolve().parent.parent          # <skills 安装根目录>/reflection-compound
SKILLS_ROOT = SKILL_DIR.parent                              # <skills 安装根目录>

# workspace 根推导：找 workspace 特征文件
WORKSPACE_SIGNATURES = ["MEMORY.md", "SOUL.md", "AGENTS.md"]
OPENCLAW_TOKENS = [".openclaw", "openclaw"]

def resolve_workspace(root_arg: str | None) -> Path:
    if root_arg:
        return Path(root_arg).expanduser().resolve()
    env = os.environ.get("OPENCLAW_WORKSPACE")
    if env:
        return Path(env).expanduser().resolve()
    # 路径单一源优先（2026-10-23 迁移：教训库已由 ~/.openclaw/workspace 迁至 ~/.workbuddy）
    try:
        from _paths import WORKSPACE as _native_workspace
        return _native_workspace
    except Exception:  # noqa: BLE001  独立复制运行时回落旧上溯逻辑
        pass
    # 旧逻辑兜底：上溯 ~/.workbuddy/skills/reflection-compound → ~/.workbuddy
    cur = SKILLS_ROOT
    for _ in range(8):
        # 优先：直接命中 workspace 特征文件
        for sig in WORKSPACE_SIGNATURES:
            if (cur / sig).exists():
                return cur
        # 次之：.openclaw 目录
        for token in OPENCLAW_TOKENS:
            sub = cur / token / "workspace"
            if sub.exists() and (sub / "MEMORY.md").exists():
                return sub
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    # 兜底已知路径
    default = Path.home() / ".workbuddy"
    if default.exists():
        return default
    return Path.cwd().resolve()


def find_learnings_py(workspace: Path) -> Path:
    """按优先级查找 learnings.py"""
    candidates = [
        workspace / "skills" / "self-improving-compound" / "scripts" / "learnings.py",
        SKILLS_ROOT / "self-improving-compound" / "scripts" / "learnings.py",
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        f"learnings.py not found. Searched:\n  - {candidates[0]}\n  - {candidates[1]}\n"
        "请确认 self-improving-compound 已安装。"
    )


TYPE_MAP = {
    "learning": "log-learning",
    "correction": "log-correction",
    "error": "log-error",
    "feature": "log-feature",
}


def run_learnings(workspace: Path, subcmd: str, extra_args: list[str]) -> int:
    lp = find_learnings_py(workspace)
    cmd = [sys.executable, "-X", "utf8", str(lp), "--root", str(workspace), subcmd] + extra_args
    print(f"[log_lesson] 执行: {' '.join(cmd)}")
    result = subprocess.run(cmd, check=False)
    return result.returncode


def run_search(workspace: Path, query: str) -> None:
    if not query.strip():
        return
    print(f"[log_lesson] 查重搜索: {query!r}")
    try:
        lp = find_learnings_py(workspace)
        subprocess.run(
            [sys.executable, "-X", "utf8", str(lp), "--root", str(workspace), "search", query, "--limit", "5"],
            check=False,
        )
    except Exception as e:  # noqa: BLE001
        print(f"[log_lesson] 查重跳过 (非致命): {e}", file=sys.stderr)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="复盘→经验沉淀 桥接脚本")
    parser.add_argument("--type", required=True, choices=list(TYPE_MAP.keys()),
                        help="记录类型: learning/correction/error/feature")
    parser.add_argument("--summary", required=True, help="一句话结论（必填）")
    parser.add_argument("--details", help="背景/修复/预防（learning/error/feature 用）")
    parser.add_argument("--correct", help="正确做法（correction 用，必填）")
    parser.add_argument("--pattern", help="稳定 Pattern-Key，格式 project:key 或 domain:key")
    parser.add_argument("--area", help="领域标签，如 domain:pdf / project:xxx")
    parser.add_argument("--next-action", help="下次预防措施/行动项")
    parser.add_argument("--root", help="workspace 根目录（默认 OPENCLAW_WORKSPACE 或推导）")
    parser.add_argument("--force", action="store_true", help="跳过去重检查")
    parser.add_argument("--no-dedup", action="store_true", help="不执行查重搜索（仅写入）")
    args = parser.parse_args(argv)

    workspace = resolve_workspace(args.root)
    print(f"[log_lesson] workspace: {workspace}")

    if not args.no_dedup and not args.force:
        run_search(workspace, f"{args.summary} {args.details or ''} {args.pattern or ''}".strip())

    subcmd = TYPE_MAP[args.type]
    extra: list[str] = ["--summary", args.summary]
    if args.type == "correction":
        if not args.correct:
            print("[log_lesson] 错误: --correct is required for type=correction", file=sys.stderr)
            return 1
        extra += ["--correct", args.correct]
    else:
        if args.details:
            extra += ["--details", args.details]
    if args.pattern:
        extra += ["--pattern", args.pattern]
    if args.area:
        extra += ["--area", args.area]
    if args.next_action:
        extra += ["--next-action", args.next_action]
    if args.force:
        extra.append("--force")

    return run_learnings(workspace, subcmd, extra)


if __name__ == "__main__":
    sys.exit(main())
