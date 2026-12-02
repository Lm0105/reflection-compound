# -*- coding: utf-8 -*-
"""
learnings.py - FTS5 教训检索 + 统计（来自 self-improving-compound）

本文件为 reflection-compound 提供 search/stats CLI 命令。
核心 FTS5 规则：
  - `:` 是列过滤操作符（col:term），不是普通字符
  - 查询 pattern 值含冒号：用 pattern:"exec:python"（引号使冒号变普通字符）
  - 内部引号需转义：fts5_escape() 函数处理

Usage:
  python learnings.py search <query> [--limit N] [--type TYPE]
  python learnings.py stats
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from _paths import WORKSPACE, DB_PATH  # 路径单一源（2026-10-23 迁移）


def resolve_db(root: Path) -> Path:
    for p in [
        root / "learning/pipeline/learning/memory_tree/chunks.db",
        root / "learning/memory_tree/chunks.db",
    ]:
        if p.exists(): return p
    for db in root.rglob("chunks.db"):
        return db
    raise FileNotFoundError("chunks.db not found")


def open_db(root: Path) -> sqlite3.Connection:
    db = resolve_db(root)
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def fts5_escape(query: str) -> str:
    """将查询字符串转义为 FTS5 安全格式。
    FTS5 特殊字符：" ( ) * : ^ - +
    转义方式：包裹在双引号中（内部双引号用 \" 转义）。
    当查询字符串含冒号时，必须用引号包裹才能将冒号当作普通字符搜索。
    示例：fts5_escape("exec:python") → '"exec:python"'
          fts5_escape("PowerShell 编码") → 'PowerShell 编码'
    """
    special = '"():*^-+'
    if any(c in query for c in special):
        q = query.replace('"', '\\"')
        return f'"{q}"'
    return query


def cmd_search(root: Path, query: str, limit: int, lesson_type: str):
    conn = open_db(root)
    params = []
    where_parts = ["lessons_fts MATCH ?"]
    params.append(fts5_escape(query))

    if lesson_type:
        where_parts.append("lesson_type = ?")
        params.append(lesson_type)

    where_parts.append("lifecycle_status != 'archived'")
    params.append(limit)
    sql_where = " AND ".join(where_parts)

    sql = """
        SELECT v.id, v.lesson_type, v.summary, v.pattern, v.area,
               v.value_score, v.lifecycle_status, v.timestamp_ms,
               snippet(lessons_fts, 2, '【', '】', '…', 32) as snippet
        FROM lessons_fts f
        JOIN lessons_v2 v ON v.id = f.id
        WHERE {}
        ORDER BY rank
        LIMIT ?
    """.format(sql_where)
    rows = conn.execute(sql, params).fetchall()
    conn.close()

    if not rows:
        print(f"[search] 无匹配：{query}")
        return 0
    print(f"[search] 找到 {len(rows)} 条匹配：")
    for r in rows:
        ts = datetime.fromtimestamp(r['timestamp_ms']/1000, tz=timezone.utc).strftime('%Y-%m-%d')
        snippet = (r['snippet'] or r['summary'] or '')[:100].replace('\n', ' ')
        print(f"  [{r['lesson_type']:12}] {r['id'][:12]}  score={r['value_score']:.1f}  {ts}  {snippet}")
    return 0


def cmd_stats(root: Path):
    conn = open_db(root)
    cur = conn.cursor()
    cur.execute("SELECT lesson_type, COUNT(*), AVG(value_score) FROM lessons_v2 "
                "WHERE lifecycle_status!='archived' GROUP BY lesson_type")
    print("=== 按类型统计 ===")
    for row in cur.fetchall():
        print(f"  {row[0]:12}  {row[1]:3} 条  avg_score={row[2]:.2f}")
    cur.execute("SELECT COUNT(*) FROM lessons_v2 WHERE lifecycle_status='pending'")
    print(f"  pending:    {cur.fetchone()[0]} 条")
    cur.execute("SELECT COUNT(*) FROM lessons_v2 WHERE lifecycle_status='archived'")
    print(f"  archived:   {cur.fetchone()[0]} 条")
    cur.execute("SELECT COUNT(*) FROM lessons_v2")
    print(f"  总计:       {cur.fetchone()[0]} 条")
    conn.close()
    return 0


def search_main(argv=None) -> int:
    """供 __main__.py 调用"""
    parser = argparse.ArgumentParser(description="FTS5 教训检索")
    parser.add_argument("query", nargs='?', default='')
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--type",  dest="lesson_type", default=None,
                        choices=['learning','correction','error','feature'])
    args = parser.parse_args(argv or [])

    root = WORKSPACE
    return cmd_search(root, args.query, args.limit, args.lesson_type)


def stats_main(argv=None) -> int:
    """供 __main__.py 调用"""
    root = WORKSPACE
    return cmd_stats(root)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="learnings FTS5 检索")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_search = sub.add_parser("search", help="检索教训")
    p_search.add_argument("query")
    p_search.add_argument("--limit", type=int, default=10)
    p_search.add_argument("--type", dest="lesson_type", default=None)
    sub.add_parser("stats", help="统计信息")
    # 2026-10-23 修：原为 argv or []，导致脚本方式调用时永远拿到空参数（报 required: cmd）
    args = parser.parse_args(argv)

    root = WORKSPACE
    if args.cmd == "search":
        return cmd_search(root, args.query, args.limit, args.lesson_type)
    elif args.cmd == "stats":
        return cmd_stats(root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
