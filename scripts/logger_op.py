#!/usr/bin/env python3
"""
logger_op.py - JSONL 操作审计日志

记录每次 log/promote/extract/archive 操作，用于审计和质量追踪。

日志文件: <WORKSPACE>/logs/reflection_compound_audit.jsonl
          默认 WORKSPACE = ~/.workbuddy（2026-10-23 迁移；旧路径 ~/.openclaw/workspace 仅在无新库时兜底）
          解析逻辑见 scripts/_paths.py

每行格式:
{
  "ts": "2026-08-16T15:50:00+08:00",
  "action": "log|promote|extract|archive",
  "trigger": "reflection_gate|manual|promote_script|extract_script",
  "user_confirmed": true,
  "lesson_id": "xxx",
  "pattern": "exec:powershell",
  "score": 0.7,
  "result": "admitted|promoted|extracted|archived",
  "error": null
}
"""
from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# ─── 路径常量 ────────────────────────────────────────────────────────────────
from _paths import WORKSPACE, LOG_DIR  # 路径单一源（2026-10-23 迁移）
LOG_FILE   = LOG_DIR / "reflection_compound_audit.jsonl"

# 锁：多线程安全写
_write_lock = threading.Lock()


def _now_iso() -> str:
    """返回带时区的 ISO 8601 时间戳"""
    return datetime.now(timezone.utc).astimezone().isoformat()


def log_operation(
    action: str,
    trigger: str,
    user_confirmed: bool,
    lesson_id: str,
    pattern: str = "",
    score: Optional[float] = None,
    result: str = "",
    error: Optional[str] = None,
    log_path: Optional[Path] = None,
) -> None:
    """
    记录一条操作日志到 JSONL 文件。

    Parameters
    ----------
    action       : "log" | "promote" | "extract" | "archive"
    trigger      : 触发来源（见下）
    user_confirmed: 是否经人工确认
    lesson_id    : lesson 唯一标识
    pattern      : pattern key
    score        : value_score（可选）
    result       : 操作结果
    error        : 错误信息（失败时填写）
    log_path     : 日志文件路径（测试用）
    """
    if action not in ("log", "promote", "extract", "archive"):
        raise ValueError(f"Invalid action: {action!r}")

    entry = {
        "ts":             _now_iso(),
        "action":         action,
        "trigger":        trigger,
        "user_confirmed": user_confirmed,
        "lesson_id":      lesson_id,
        "pattern":        pattern,
        "score":          score,
        "result":         result,
        "error":          error,
    }

    # 安全序列化（处理 emoji 等）
    line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))

    target = log_path or LOG_FILE
    target.parent.mkdir(parents=True, exist_ok=True)

    with _write_lock:
        with target.open("a", encoding="utf-8", errors="replace") as fh:
            fh.write(line + "\n")


def read_audit_log(
    log_path: Optional[Path] = None,
    limit: int = 100,
) -> list[dict]:
    """读取最近 N 条审计日志（用于调试）"""
    target = log_path or LOG_FILE
    if not target.exists():
        return []

    entries = []
    with target.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return entries[-limit:]


def audit_summary(log_path: Optional[Path] = None) -> dict:
    """生成审计摘要"""
    entries = read_audit_log(log_path, limit=10000)
    if not entries:
        return {"total": 0}

    from collections import Counter
    action_cnt  = Counter(e.get("action") for e in entries)
    result_cnt  = Counter(e.get("result") for e in entries)
    trigger_cnt = Counter(e.get("trigger") for e in entries)
    error_cnt   = sum(1 for e in entries if e.get("error"))

    return {
        "total":        len(entries),
        "by_action":    dict(action_cnt),
        "by_result":    dict(result_cnt),
        "by_trigger":   dict(trigger_cnt),
        "error_count":  error_cnt,
        "first_entry":  entries[0].get("ts") if entries else None,
        "last_entry":   entries[-1].get("ts") if entries else None,
    }


# ─── 便捷包装 ────────────────────────────────────────────────────────────────

def log_lesson(
    lesson_id: str,
    pattern: str = "",
    user_confirmed: bool = False,
    result: str = "admitted",
    log_path: Optional[Path] = None,
) -> None:
    log_operation(
        action="log", trigger="reflection_gate", user_confirmed=user_confirmed,
        lesson_id=lesson_id, pattern=pattern, result=result, log_path=log_path,
    )


def log_promote(
    lesson_id: str,
    pattern: str = "",
    score: Optional[float] = None,
    user_confirmed: bool = False,
    log_path: Optional[Path] = None,
) -> None:
    log_operation(
        action="promote", trigger="promote_script",
        user_confirmed=user_confirmed, lesson_id=lesson_id,
        pattern=pattern, score=score, result="promoted", log_path=log_path,
    )


def log_extract(
    lesson_id: str,
    pattern: str = "",
    score: Optional[float] = None,
    user_confirmed: bool = True,
    log_path: Optional[Path] = None,
) -> None:
    log_operation(
        action="extract", trigger="extract_script",
        user_confirmed=user_confirmed, lesson_id=lesson_id,
        pattern=pattern, score=score, result="extracted", log_path=log_path,
    )


def log_archive(
    lesson_id: str,
    pattern: str = "",
    score: Optional[float] = None,
    log_path: Optional[Path] = None,
) -> None:
    log_operation(
        action="archive", trigger="promote_script",
        user_confirmed=False, lesson_id=lesson_id,
        pattern=pattern, score=score, result="archived", log_path=log_path,
    )


# ─── CLI ─────────────────────────────────────────────────────────────────────

def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="reflection-compound 操作审计")
    parser.add_argument("--read", action="store_true", help="读取审计日志")
    parser.add_argument("--summary", action="store_true", help="输出摘要")
    parser.add_argument("--limit", type=int, default=20, help="读取条数")
    args = parser.parse_args(argv or [])

    if args.summary:
        s = audit_summary()
        print(json.dumps(s, ensure_ascii=False, indent=2))
    elif args.read:
        entries = read_audit_log(limit=args.limit)
        for e in entries:
            print(json.dumps(e, ensure_ascii=False))
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
