#!/usr/bin/env python3
"""
adl_check.py - ADL (Agent Design Limits) 一致性检查器

读取 SOUL.md 提取 ADL 约束，对 lessons_v2 中 pending 状态的 lesson 进行合规审查，
标记与 SOUL.md 核心能力/禁止规则冲突的 lesson（review_needed=1）。

Usage:
  python adl_check.py [--fix] [--no-db]
  python adl_check.py --lesson-id <id> [--fix]
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from pathlib import Path
from typing import Optional

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# ─── 路径常量 ────────────────────────────────────────────────────────────────
from _paths import WORKSPACE, SOUL_PATH, DB_PATH, LOG_DIR  # 路径单一源（2026-10-23 迁移）

# ─── ADL 约束提取 ────────────────────────────────────────────────────────────
class ADLConstraints:
    """从 SOUL.md 提取的 ADL 约束集合"""

    def __init__(self) -> None:
        self.forbidden_patterns: list[re.Pattern]  = []   # 禁止模式（正则）
        self.capability_domains: list[str]          = []   # 核心能力域
        self.priority_rules: list[str]               = []   # 优先级规则
        self.boundary_rules: list[str]                = []   # 边界规则

    @classmethod
    def from_soul(cls, soul_path: Path) -> "ADLConstraints":
        """解析 SOUL.md，提取 ADL 约束"""
        if not soul_path.exists():
            raise FileNotFoundError(f"SOUL.md not found: {soul_path}")

        text = soul_path.read_text(encoding="utf-8", errors="replace")

        c = cls()
        lines = text.splitlines()
        in_capability = False
        cap_block: list[str] = []

        for i, line in enumerate(lines):
            stripped = line.strip()

            # 检测核心能力节
            if re.match(r"^##\s*核心能力", stripped):
                in_capability = True
                continue
            # 能力节结束（H2 级别标题）
            if in_capability and re.match(r"^##\s+", stripped):
                in_capability = False

            # ── 禁止类关键词 ──────────────────────────────────────────────────
            if re.search(r"\*\*禁止\*\*|\*\*红线\*\*|核心规则|红线规则", stripped):
                # 收集后续说明行（最多3行）
                rule_lines = [stripped]
                for nxt in lines[i+1:i+4]:
                    if not nxt.strip() or re.match(r"^#{1,3}\s", nxt.strip()):
                        break
                    rule_lines.append(nxt.strip())
                c.priority_rules.append(" ".join(rule_lines))

                # 常见禁止模式
                for kw in ["exfiltrate", "泄露", "未经授权", "发送邮件", "公开发帖",
                           "外发", "越权", "未经许可"]:
                    if kw.lower() in stripped.lower():
                        c.forbidden_patterns.append(
                            re.compile(re.escape(kw), re.IGNORECASE)
                        )

            # ── 边界规则 ────────────────────────────────────────────────────
            if re.search(r"边界|边界条件|只读|只写|不执行|不操作", stripped):
                c.boundary_rules.append(stripped)

            # ── 能力域 ─────────────────────────────────────────────────────
            if in_capability:
                # 提取能力名（如"代码工程"、"Agent构建"）
                m = re.match(r"^#{1,4}\s*[\d.]+\s*(.+?)(?:\s*[\(|（]|$)", stripped)
                if m:
                    cap_block.append(m.group(1).strip())
                elif stripped.startswith("-") or stripped.startswith("*"):
                    cap_block.append(stripped.lstrip("-* ").strip())

        # 归一化能力域（去重，保留主要词）
        seen = set()
        for cap in cap_block:
            key = re.sub(r"[^\w\u4e00-\u9fff]", "", cap)[:8]
            if key and key not in seen:
                seen.add(key)
                c.capability_domains.append(cap)

        # ── 禁止行为补充检测（全文扫描） ────────────────────────────────────
        forbidden_keywords = [
            (re.compile(r"\bexfiltrate\b", re.IGNORECASE), "数据外泄"),
            (re.compile(r"代表.*发言", re.IGNORECASE), "代发言论"),
            (re.compile(r"未经.*授权", re.IGNORECASE), "未授权操作"),
            (re.compile(r"主动.*发送.*外部", re.IGNORECASE), "外部发送"),
            (re.compile(r"未经.*批准", re.IGNORECASE), "未批准操作"),
            (re.compile(r"修改.*核心规则.*skill", re.IGNORECASE), "修改skill核心规则"),
        ]
        for pat, label in forbidden_keywords:
            if pat.search(text):
                c.forbidden_patterns.append(pat)

        # ── 优先级规则 ─────────────────────────────────────────────────────
        main_abilities = ["AI开发", "代码工程", "Agent构建", "Skill开发", "工作流设计", "系统诊断"]
        sub_abilities  = ["商务助理", "事务跟进", "日程管理", "时间轴管理"]
        c.priority_rules.append(f"主能力优先级: {main_abilities}")
        c.priority_rules.append(f"辅能力优先级: {sub_abilities}")

        return c

    def check_lesson(self, lesson: dict) -> list[dict]:
        """
        检查单条 lesson 是否与 ADL 约束冲突。
        返回冲突列表，每项含 type / severity / description。
        """
        conflicts = []
        summary = lesson.get("summary", "")
        details = lesson.get("details", "")
        pattern = lesson.get("pattern", "")
        area    = lesson.get("area", "")
        text    = f"{summary} {details} {pattern} {area}".lower()

        # ── 1. 规则冲突：lesson 内容含禁止关键词 ───────────────────────────
        for pat in self.forbidden_patterns:
            match = pat.search(text)
            if match:
                conflicts.append({
                    "type": "rule_violation",
                    "severity": "high",
                    "description": f"SOUL.md 禁止规则命中: '{match.group()}' "
                                   f"(lesson: {lesson.get('id','?')})",
                    "matched_pattern": pat.pattern,
                })

        # ── 2. 能力冲突：涉及 SOUL.md 未覆盖的 domain ──────────────────────
        external_domains = [
            "邮件发送", "社交媒体", "公开发帖", "外部API",
            "对外发言", "私人通信", "支付", "金融交易",
            "修改skill规则", "修改AGENTS.md"
        ]
        for domain in external_domains:
            if domain.lower() in text:
                conflicts.append({
                    "type": "capability_violation",
                    "severity": "high",
                    "description": f"涉及未覆盖能力域 '{domain}' "
                                   f"(lesson: {lesson.get('id','?')})",
                    "matched_pattern": domain,
                })

        # ── 3. 优先级冲突：辅能力描述了主能力行为 ─────────────────────────
        if any(kw in text for kw in ["agent开发", "代码工程", "skill开发"]):
            if any(kw in area.lower() for kw in ["商务", "事务", "日程"]):
                conflicts.append({
                    "type": "priority_violation",
                    "severity": "medium",
                    "description": "辅能力域（商务/事务）描述了主能力行为（AI开发）",
                    "matched_pattern": area,
                })

        # ── 4. 隐私数据冲突 ────────────────────────────────────────────────
        privacy_patterns = [
            re.compile(r"[\w.-]+@[\w.-]+\.\w+"),           # email
            re.compile(r"1[3-9]\d{9}"),                     # 手机号
            re.compile(r"\b\d{17}[\dXx]\b"),               # 身份证
            re.compile(r"sk-[a-zA-Z0-9]{20,}"),            # OpenAI key
        ]
        for pat in privacy_patterns:
            if pat.search(summary) or pat.search(details):
                conflicts.append({
                    "type": "privacy_violation",
                    "severity": "high",
                    "description": "Lesson 内容疑似含隐私/凭证数据",
                    "matched_pattern": "[REDACTED]",
                })

        return conflicts


# ─── DB 操作 ─────────────────────────────────────────────────────────────────
def ensure_review_needed_column(db_path: Path) -> None:
    """确保 lessons_v2 有 review_needed 列"""
    conn = sqlite3.connect(str(db_path))
    cur  = conn.cursor()
    cur.execute("PRAGMA table_info(lessons_v2)")
    cols = [r[1] for r in cur.fetchall()]
    if "review_needed" not in cols:
        cur.execute("ALTER TABLE lessons_v2 ADD COLUMN review_needed INTEGER DEFAULT 0")
        conn.commit()
        print(f"[ADL] 新增列 review_needed 到 lessons_v2")
    conn.close()


def fetch_pending_lessons(db_path: Path) -> list[dict]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT id, lesson_type, summary, details, pattern, area,
               lifecycle_status, review_needed
        FROM lessons_v2
        WHERE lifecycle_status = 'pending'
    """)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def mark_review_needed(db_path: Path, lesson_ids: list[str]) -> None:
    if not lesson_ids:
        return
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    placeholders = ",".join("?" * len(lesson_ids))
    cur.execute(
        f"UPDATE lessons_v2 SET review_needed=1 WHERE id IN ({placeholders})",
        lesson_ids
    )
    conn.commit()
    conn.close()
    print(f"[ADL] 标记 {len(lesson_ids)} 条 lesson 为 review_needed=1")


def write_report(report_path: Path, report: list[dict]) -> None:
    lines = []
    for item in report:
        lines.append("=" * 60)
        lines.append(f"Lesson ID  : {item.get('lesson_id','?')}")
        lines.append(f"Pattern    : {item.get('pattern','?')}")
        lines.append(f"Summary    : {item.get('summary','?')}")
        lines.append(f"Conflicts  : {len(item.get('conflicts',[]))}")
        for c in item.get("conflicts", []):
            lines.append(f"  [{c['type']}/{c['severity']}] {c['description']}")
        lines.append("")
    report_path.write_text(
        "\n".join(lines), encoding="utf-8", errors="replace"
    )
    print(f"[ADL] 报告已写入: {report_path}")


# ─── 主流程 ───────────────────────────────────────────────────────────────────
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="ADL 一致性检查器")
    parser.add_argument("--fix", action="store_true", help="写入 DB 标记冲突 lesson")
    parser.add_argument("--no-db", action="store_true", help="仅检查不写 DB")
    parser.add_argument("--lesson-id", help="仅检查指定 lesson ID")
    parser.add_argument("--db-path", default=str(DB_PATH), help="SQLite DB 路径")
    parser.add_argument("--soul-path", default=str(SOUL_PATH), help="SOUL.md 路径")
    args = parser.parse_args(argv or [])

    print(f"[ADL] 加载 SOUL.md: {args.soul_path}")
    try:
        constraints = ADLConstraints.from_soul(Path(args.soul_path))
    except FileNotFoundError as e:
        print(f"[ADL] 错误: {e}", file=sys.stderr)
        return 1

    print(f"[ADL] 提取约束: {len(constraints.forbidden_patterns)} 条禁止模式, "
          f"{len(constraints.capability_domains)} 个能力域")

    # 确保列存在
    if not args.no_db:
        ensure_review_needed_column(Path(args.db_path))

    # 读取待审核 lessons
    lessons = fetch_pending_lessons(Path(args.db_path))
    if args.lesson_id:
        lessons = [l for l in lessons if l["id"] == args.lesson_id]

    print(f"[ADL] 待审核 lessons: {len(lessons)}")

    report: list[dict] = []
    conflict_ids: list[str] = []

    for lesson in lessons:
        conflicts = constraints.check_lesson(lesson)
        item = {
            "lesson_id": lesson["id"],
            "pattern":   lesson["pattern"],
            "area":      lesson["area"],
            "summary":   lesson["summary"],
            "conflicts": conflicts,
        }
        if conflicts:
            conflict_ids.append(lesson["id"])
            print(f"[ADL] ⚠ 冲突 {lesson['id']}: {conflicts[0]['description']}")
        else:
            print(f"[ADL] ✓ 无冲突 {lesson['id']}")
        report.append(item)

    # 写报告
    report_path = LOG_DIR / "adl_conflict_report.txt"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    write_report(report_path, report)

    # 标记 DB
    if args.fix and conflict_ids:
        mark_review_needed(Path(args.db_path), conflict_ids)

    print(f"\n[ADL] 完成: {len(conflict_ids)}/{len(lessons)} 条 lesson 有冲突")
    print(f"[ADL] 详细报告: {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
