# -*- coding: utf-8 -*-
"""
reflection-compound CLI 统一入口
用法：python -m reflection_compound <command> [args]
或：python scripts/__main__.py <command> [args]
"""
import sys as _sys
import os
from pathlib import Path

# 动态添加 scripts 目录到 sys.path（让子模块可导入）
_script_dir = os.path.dirname(os.path.abspath(__file__))
if _script_dir not in _sys.path:
    _sys.path.insert(0, _script_dir)

SKILL_ROOT = Path(__file__).parent.parent.resolve()
from _paths import WORKSPACE, DB_PATH as DB  # 路径单一源（2026-10-23 迁移）

def _run(module, func='main', argv=None):
    """动态调用子模块的 main() 函数"""
    if argv is None:
        argv = _sys.argv[2:]
    mod = __import__(module, fromlist=[func])
    fn = getattr(mod, func, None) or getattr(mod, 'cli', None) or getattr(mod, 'main')
    return fn(argv)

COMMANDS = {
    'log':      ('log_lesson',      'main'),
    'search':   ('learnings',       'search_main'),
    'stats':    ('learnings',       'stats_main'),
    'capture':  ('capture_gate',    'main'),
    'adl':      ('adl_check',       'main'),
    'promote':  ('promote',         'main'),
    'extract':  ('extract',         'main'),
    'evals':    ('run_evals',       'main'),
    'help':     ('__main__',        'help'),
}

def main(argv=None):
    if argv is None:
        argv = _sys.argv[1:]
    if not argv or argv[0] == 'help':
        help(argv)
        return 0
    cmd = argv[0]
    if cmd not in COMMANDS:
        print(f"未知命令: {cmd}")
        help(argv)
        return 1
    module, func = COMMANDS[cmd]
    return _run(module, func, argv[1:])

def help(argv):
    print("""reflection-compound CLI

用法: python -m reflection_compound <command> [args]

命令:
  log      <--type> <--summary> <--details> [options]   写入经验教训
  search   <关键词> [--type] [--limit]                  FTS5检索教训
  stats                                            统计教训数量
  capture   [--dry-run]                               捕获门控检查
  adl       [--fix]                                   ADL一致性检查
  promote   [--threshold] [--dry-run]                 晋升pending教训
  extract   [--extract-threshold] [--dry-run]         技能提取
  evals     [--verbose]                               运行测试套件
  help                                               显示此帮助

示例:
  python -m reflection_compound log --type learning --summary "测试" --pattern "exec:test"
  python -m reflection_compound search "PowerShell 编码" --limit 5
  python -m reflection_compound promote --threshold 0.5 --dry-run
""")

if __name__ == '__main__':
    _sys.exit(main() or 0)
