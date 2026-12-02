#!/usr/bin/env python3
"""
run_evals.py - Phase 3 测试套件入口脚本

依次运行三个测试模块：
1. test_reflection_gate.py  - 捕获门控测试
2. test_lesson_retrieval.py - FTS5 检索测试
3. test_promotion.py         - 晋升机制测试

Usage:
  python run_evals.py [--verbose] [--db-path <path>]
  python run_evals.py --file test_reflection_gate.py
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import Optional

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# resolve evals/ relative to skill root (sibling of scripts/)
SCRIPT_DIR = Path(__file__).parent.resolve()       # .../reflection-compound/scripts
EVALS_DIR  = SCRIPT_DIR.parent / "evals"           # .../reflection-compound/evals
from _paths import DB_PATH  # 路径单一源（2026-10-23 迁移）

TEST_FILES = [
    "test_reflection_gate.py",
    "test_lesson_retrieval.py",
    "test_promotion.py",
]


def run_pytest(test_file: Path, verbose: bool, db_path: Optional[Path]) -> int:
    """运行单个 pytest 文件"""
    cmd = [
        sys.executable, "-X", "utf8", "-m", "pytest",
        str(test_file),
        "-v" if verbose else "-q",
        "--tb=short",
    ]
    env = dict(__import__("os").environ)
    if db_path:
        env["REFLECTION_DB_PATH"] = str(db_path)

    print(f"\n{'='*60}")
    print(f"Running: {test_file.name}")
    print(f"{'='*60}")
    result = subprocess.run(cmd, env=env)
    return result.returncode


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Phase 3 评估测试套件")
    parser.add_argument("--verbose", action="store_true", help="详细输出")
    parser.add_argument("--db-path", default=str(DB_PATH), help="SQLite DB 路径")
    parser.add_argument("--file", help="仅运行指定测试文件")
    args = parser.parse_args(argv or [])

    if not EVALS_DIR.exists():
        print(f"[evals] 错误: 测试目录不存在: {EVALS_DIR}", file=sys.stderr)
        return 1

    files_to_run = [EVALS_DIR / args.file] if args.file else [
        EVALS_DIR / f for f in TEST_FILES
    ]

    print(f"[evals] Phase 3 评估测试套件")
    print(f"[evals] DB: {args.db_path}")
    print(f"[evals] 测试文件: {[f.name for f in files_to_run]}")

    results: dict[str, int] = {}
    for tf in files_to_run:
        if not tf.exists():
            print(f"[evals] ⚠ 跳过不存在: {tf}", file=sys.stderr)
            results[tf.name] = -1
            continue
        ret = run_pytest(tf, args.verbose, Path(args.db_path))
        results[tf.name] = ret

    # 汇总报告
    print(f"\n{'='*60}")
    print("Phase 3 评估报告汇总")
    print(f"{'='*60}")
    all_passed = True
    for name, ret in results.items():
        status = "✅ PASS" if ret == 0 else ("⚠ SKIP" if ret == -1 else f"❌ FAIL ({ret})")
        if ret != 0:
            all_passed = False
        print(f"  {name}: {status}")

    print(f"\n总体: {'✅ 全部通过' if all_passed else '❌ 存在失败'}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
