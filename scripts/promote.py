# -*- coding: utf-8 -*-
"""
promote.py — Phase 2 晋升机制
评分公式: score = recall*0.3 + correction*0.5 + pattern_hits*0.2
- recall: 该 lesson 被检索命中次数（从 FTS5 rank 推导）
- correction: 后续被修正/覆盖次数（暂无，用 value_score 代理，>0 = +1）
- pattern_hits: 与现有 patterns 目录匹配数（精准/模糊双检）

阈值:
  score ≥ 0.5 → promote（pending → admitted）
  score ≥ 2.5 → 标记 extract（技能提取候选）

Usage:
  python promote.py [--dry-run] [--root R] [--threshold N]
"""
import argparse, os, re, sqlite3, sys, glob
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


def load_patterns() -> list[dict]:
    """加载 experience_pool/patterns/ 下所有 PAT-*.md，提取 pattern key"""
    patterns = []
    pat_dir = WORKSPACE / "experience_pool" / "patterns"
    if not pat_dir.exists():
        return patterns
    for f in sorted(pat_dir.glob("PAT-*.md")):
        key = f.stem  # e.g. PAT-001
        content = f.read_text(encoding='utf-8')
        # 提取适用场景关键词
        scene = re.search(r'\*\*适用场景\*\*[：:]*(.+)', content)
        scene_text = scene.group(1).strip() if scene else ''
        # 提取规避规则关键词
        rule = re.search(r'\*\*规避规则\*\*[：:]*(.+)', content)
        rule_text = rule.group(1).strip() if rule else ''
        patterns.append({
            'key': key,
            'scene': scene_text,
            'rule': rule_text,
        })
    return patterns


def compute_pattern_hits(lesson_pattern: str, lesson_area: str,
                         lesson_summary: str, patterns: list[dict]) -> tuple[float, int]:
    """计算与现有 patterns 的匹配程度。
    
    Returns:
        (normalized_score, raw_match_count)
        normalized_score: 0.0~3.0（raw_count 归一化，用于 FTS5 权重）
        raw_match_count:  0~N（用于晋升公式）
    
    关键词提取：中文用 2 字符 min（"中文路径" 拆成 "中文"+"路径"）
    英文用 3 字符 min（"edit" 等短词直接匹配）
    """
    def extract_keywords(text: str):
        chinese = re.findall(r'[\u4e00-\u9fff]{2,}', text)
        english = re.findall(r'[a-zA-Z0-9]{3,}', text)
        return set(chinese + english)

    if not lesson_pattern:
        return 0.0, 0
    # 检查字段
    p_key    = lesson_pattern.lower()
    p_suffix = p_key.split(':')[-1] if ':' in p_key else p_key
    a_lower  = (lesson_area or '').lower()
    s_lower  = (lesson_summary or '').lower()

    raw_count = 0
    for pat in patterns:
        scene_kw = extract_keywords(pat['scene'])
        rule_kw  = extract_keywords(pat['rule'])
        all_kw   = scene_kw | rule_kw
        hits = sum(
            1 for kw in all_kw
            if kw.lower() in p_key or kw.lower() in a_lower or kw.lower() in s_lower
        )
        if hits >= 2:
            raw_count += 1
    return min(raw_count / 3.0, 1.0), raw_count  # normalized, raw


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root",   default=None)
    ap.add_argument("--dry-run", action="store_true",
                   help="只计算分数，不实际写入")
    ap.add_argument("--threshold", type=float, default=0.5,
                   help="晋升阈值（默认 0.5）：单条 pattern 匹配即晋升")
    ap.add_argument("--extract-threshold", type=float, default=2.5,
                   help="技能提取阈值（默认 2.5）")
    args = ap.parse_args(argv or [])

    if args.root:
        root = Path(args.root).resolve()
    elif os.environ.get("OPENCLAW_WORKSPACE"):
        root = Path(os.environ["OPENCLAW_WORKSPACE"]).resolve()
    else:
        root = WORKSPACE

    db = resolve_db(root)
    print(f"[promote] DB: {db}")
    conn = sqlite3.connect(str(db))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    patterns = load_patterns()
    print(f"[promote] 加载 {len(patterns)} 个现有 patterns")
    for p in patterns:
        print(f"  {p['key']}: {p['scene'][:50]}")

    # 找出可晋升的 lesson（lifecycle_status = pending 或首次打分）
    cur.execute("""
        SELECT id, lesson_type, summary, pattern, area, value_score, lifecycle_status
        FROM lessons_v2
        WHERE lifecycle_status IN ('pending', 'admitted')
          AND pattern IS NOT NULL AND pattern != ''
        ORDER BY timestamp_ms DESC
    """)
    lessons = cur.fetchall()
    print(f"\n[promote] 待评估: {len(lessons)} 条")

    promoted = []
    extract_candidates = []

    for lesson in lessons:
        lid = lesson['id']
        norm_hits, raw_hits = compute_pattern_hits(
            lesson['pattern'], lesson['area'],
            lesson['summary'], patterns
        )
        # value_score 代理 correction 信号（>0 表示被修正过）
        correction = 1.0 if lesson['value_score'] > 0 else 0.0
        # recall：raw_hits >= 1 即 +1
        recall = 1.0 if raw_hits >= 1 else 0.0
        # score = recall*0.3 + correction*0.5 + raw_hits*0.2
        score = recall * 0.3 + correction * 0.5 + raw_hits * 0.2
        score = round(score, 2)

        action = "跳过"
        if score >= args.extract_threshold:
            action = f"⭐ 技能提取候选 (score={score})"
            extract_candidates.append(dict(lesson, score=score))
        elif score >= args.threshold:
            action = f"✅ 晋升 (score={score})"
            promoted.append((lid, score))
        else:
            action = f"保留 (score={score})"

        print(f"  {lid[:12]} [{lesson['lesson_type']:12}] "
              f"pattern={lesson['pattern'][:35]:35} score={score:.2f}  {action}")

        # 写入新分数（不改变 lifecycle_status 除非晋升）
        if not args.dry_run:
            cur.execute(
                "UPDATE lessons_v2 SET value_score=? WHERE id=?",
                (score, lid))

    conn.commit()

    if args.dry_run:
        print(f"\n[DRY-RUN] 共 {len(promoted)} 条可晋升，{len(extract_candidates)} 条技能提取候选")
        conn.close()
        return 0

    # 执行晋升
    print(f"\n[promote] 执行晋升: {len(promoted)} 条")
    for lid, score in promoted:
        cur.execute(
            "UPDATE lessons_v2 SET lifecycle_status='admitted', value_score=? "
            "WHERE id=?",
            (score + 1.0, lid))  # 晋升后 +1 标记已审核
        print(f"  ✅ {lid[:12]} → admitted (score={score + 1.0:.2f})")
    conn.commit()

    if extract_candidates:
        print(f"\n⭐ 技能提取候选 ({len(extract_candidates)} 条)：")
        for c in extract_candidates:
            print(f"  {c['id'][:12]} [{c['lesson_type']:12}] {c['summary'][:60]}")

    conn.close()
    print(f"\n[promote] 完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
