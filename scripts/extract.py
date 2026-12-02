# -*- coding: utf-8 -*-
"""
extract.py — Phase 2 技能提取流水线

将高评分 lessons（pattern_hits ≥ 2.0 或 score ≥ 5.0）转化为独立 Skill 提案，
输出至 `proposals/` 目录，可直接被 skill_workshop 消费。

触发条件：
  - promote.py 输出 extract_candidates
  - 或 lessons_v2 中 value_score ≥ 5.0

输出格式：proposals/<proposal_id>.md（含 SKILL.md + 背景说明）

Usage:
  python extract.py [--dry-run] [--root R] [--min-score N] [--output DIR]
"""
import argparse, hashlib, json, os, re, sqlite3, sys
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


def slugify(text: str) -> str:
    """将文本转为 skill 目录安全 slug"""
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[-\s]+', '-', text).strip('-').lower()
    return text[:48]


def build_proposal_id(lesson_id: str, name: str) -> str:
    h = hashlib.sha256()
    h.update(lesson_id.encode('utf-8'))
    h.update(name.encode('utf-8'))
    return h.hexdigest()[:16]


def infer_skill_type(pattern: str, area: str, summary: str) -> str:
    """从 pattern/area/summary 推断 skill 类型"""
    combined = f"{pattern} {area} {summary}".lower()
    if any(k in combined for k in ['exec', 'shell', 'powershell', 'cmd', 'python', 'script']):
        return 'code-engineering'
    elif any(k in combined for k in ['docx', 'pdf', 'pptx', 'xlsx', 'document']):
        return 'document-processing'
    elif any(k in combined for k in ['workflow', 'sop', 'process', 'step']):
        return 'workflow'
    elif any(k in combined for k in ['memory', 'brain', 'reflection', 'learn']):
        return 'memory-system'
    elif any(k in combined for k in ['project', 'index', 'search', 'discovery']):
        return 'project-management'
    else:
        return 'general-purpose'


def extract_core_rule(content: str) -> str:
    """从 content 提取核心规避规则"""
    for line in content.split('\n'):
        line = line.strip()
        if line.startswith('**规避规则**') or line.startswith('**规避规则**：'):
            return re.sub(r'\*\*.*?\*\*\s*', '', line).strip()
        if line.startswith('**正确做法**') or line.startswith('**正确做法**：'):
            return re.sub(r'\*\*.*?\*\*\s*', '', line).strip()
    for line in content.split('\n'):
        line = line.strip()
        if line.startswith('**摘要**') or line.startswith('**摘要**：'):
            return re.sub(r'\*\*.*?\*\*\s*', '', line).strip()
    return content.split('\n')[1].strip() if len(content.split('\n')) > 1 else content[:100]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root",      default=None)
    ap.add_argument("--dry-run",   action="store_true")
    ap.add_argument("--min-score", type=float, default=2.0,
                    help="最小 extract_score 阈值（默认 2.0）")
    ap.add_argument("--output",    default=None,
                    help="输出目录（默认 workspace/proposals/）")
    ap.add_argument("--extract-threshold", dest="extract_threshold", type=float, default=None,
                    help="兼容 promote.py 参数名")
    args = ap.parse_args(argv or [])

    if args.extract_threshold is not None:
        args.min_score = args.extract_threshold

    if args.root:
        root = Path(args.root).resolve()
    elif os.environ.get("OPENCLAW_WORKSPACE"):
        root = Path(os.environ["OPENCLAW_WORKSPACE"]).resolve()
    else:
        root = WORKSPACE

    if args.output:
        out_dir = Path(args.output).resolve()
    else:
        out_dir = root / "proposals"

    out_dir.mkdir(parents=True, exist_ok=True)
    db = resolve_db(root)
    print(f"[extract] DB: {db}")
    print(f"[extract] 输出: {out_dir}")

    conn = sqlite3.connect(str(db))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # 加载已有 skills 避免重复
    existing_skills = set()
    skills_dir = root / "skills"
    if skills_dir.exists():
        for f in skills_dir.rglob("SKILL.md"):
            rel = f.relative_to(skills_dir).parts[0]
            existing_skills.add(rel)

    # 查询高评分 lessons（按 pattern 分组，取 group 内最高 score）
    cur.execute("""
        SELECT id, lesson_type, summary, details, pattern, area, content,
               value_score, timestamp_ms
        FROM lessons_v2
        WHERE lifecycle_status IN ('pending', 'admitted', 'promoted')
          AND pattern IS NOT NULL AND pattern != ''
          AND pattern NOT LIKE 'system:%'
        ORDER BY pattern, value_score DESC
    """)
    lessons = cur.fetchall()
    print(f"[extract] 待评估: {len(lessons)} 条")

    # 按 pattern 分组
    from collections import defaultdict
    by_pattern = defaultdict(list)
    for l in lessons:
        pat = l['pattern'] or 'other'
        by_pattern[pat].append(dict(l))

    # 对每个 pattern 组打分
    proposals = []
    for pat, group in sorted(by_pattern.items(), key=lambda x: -len(x[1])):
        top = max(group, key=lambda x: x['value_score'])
        # 评分：group 越大越值得提取
        group_size = len(group)
        top_score  = top['value_score']
        # 提取分：group_size 贡献 + score 贡献
        extract_score = group_size * 1.0 + top_score
        if extract_score < args.min_score:
            continue

        name_base = pat.split(':')[-1] if ':' in pat else pat
        skill_slug = slugify(name_base)
        if skill_slug in existing_skills:
            print(f"  [跳过] {pat} → {skill_slug}（已存在）")
            continue

        pid = build_proposal_id(top['id'], f"{name_base} 执行专家")
        proposals.append({
            'id': pid,
            'name': f"{name_base} 执行专家",
            'slug': skill_slug,
            'pattern': pat,
            'group_size': group_size,
            'top_score': top_score,
            'extract_score': extract_score,
        })
        print(f"  ⭐ {pat} → {skill_slug}（{group_size}条, score={extract_score:.1f}）")

    conn.close()

    if args.dry_run:
        print(f"\n[DRY-RUN] 拟生成 {len(proposals)} 个提案")
        return 0

    print(f"\n[extract] 生成 {len(proposals)} 个 Skill 提案：")
    today_str = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    for p in proposals:
        out_file = out_dir / f"{p['id']}.md"
        # 重新查询 lessons 用于生成内容
        conn2 = sqlite3.connect(str(db))
        conn2.row_factory = sqlite3.Row
        cur2 = conn2.cursor()
        cur2.execute("""
            SELECT summary, details FROM lessons_v2
            WHERE pattern=? AND lifecycle_status IN ('pending','admitted','promoted')
            LIMIT 5
        """, (p['pattern'],))
        related = cur2.fetchall()
        conn2.close()

        examples_lines = []
        examples_lines.append(f"> 由 reflection-compound 技能提取流水线生成 · {today_str}")
        examples_lines.append(f"> 来源教训：{p['group_size']} 条经验沉淀")
        examples_lines.append("")
        examples_lines.append("## 核心规则")
        for row in related:
            examples_lines.append(f"- {row['summary']}")
            if row['details']:
                examples_lines.append(f"  详情：{row['details'][:80]}")

        skill_md = f"""---
name: {p['name']}
description: "基于 {p['group_size']} 条经验沉淀，专注处理 {p['pattern']} 相关场景"
---

# {p['name']}

{"".join(examples_lines)}

---

_由 extract.py 自动生成 · {today_str} · reflection-compound Phase 2_
"""
        out_file.write_text(skill_md, encoding='utf-8')
        print(f"  ✅ {out_file.relative_to(root)}")

    print(f"\n[extract] 完成！{len(proposals)} 个提案已写入 {out_dir.relative_to(root)}/")
    if proposals:
        print("\n可提交至 skill_workshop：")
        for p in proposals:
            print(f"  skill_workshop inspect {p['id']}  # {p['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
