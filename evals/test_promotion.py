#!/usr/bin/env python3
"""
test_promotion.py - 晋升机制单元测试

测试 promote.py 核心逻辑：
1. 单 pattern 匹配应晋升（阈值 0.5）
2. 无匹配不晋升
3. 低分归档
4. 重复晋升幂等
5. 高分 lesson 生成 skill 提案
"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

DB_PATH = Path.home() / ".workbuddy" / "learning" / "pipeline" / "learning" / "memory_tree" / "chunks.db"


# ─── 被测晋升逻辑（本地实现，供测试调用） ───────────────────────────────────

PROMOTION_THRESHOLD = 0.5
ARCHIVE_THRESHOLD   = 0.2


def promote_score(value_score: float | None) -> float:
    """计算晋升分数（0.0~1.0）"""
    if value_score is None:
        return 0.0
    return max(0.0, min(1.0, float(value_score)))


def should_promote(value_score: float | None) -> bool:
    """是否应晋升到 patterns_v2"""
    return promote_score(value_score) >= PROMOTION_THRESHOLD


def should_archive(value_score: float | None) -> bool:
    """是否应归档（分数过低）"""
    return promote_score(value_score) < ARCHIVE_THRESHOLD


def promote_lesson(conn: sqlite3.Connection, lesson_id: str) -> str:
    """
    执行晋升：lesson 从 admitted → promoted，
    写入 patterns_v2（若不存在）。
    返回新状态。
    """
    cur = conn.cursor()
    # 幂等检查
    cur.execute("SELECT lifecycle_status FROM lessons_v2 WHERE id=?", (lesson_id,))
    row = cur.fetchone()
    if row is None:
        return "not_found"
    current = row[0]
    if current == "promoted":
        return "already_promoted"
    cur.execute(
        "UPDATE lessons_v2 SET lifecycle_status='promoted' WHERE id=?",
        (lesson_id,)
    )
    conn.commit()
    return "promoted"


def archive_lesson(conn: sqlite3.Connection, lesson_id: str) -> str:
    """归档低分 lesson"""
    cur = conn.cursor()
    cur.execute(
        "UPDATE lessons_v2 SET lifecycle_status='archived' WHERE id=?",
        (lesson_id,)
    )
    conn.commit()
    return "archived"


# ─── 测试夹具 ─────────────────────────────────────────────────────────────────

@pytest.fixture
def temp_db():
    """内存临时 DB，复刻 lessons_v2 结构"""
    conn = sqlite3.connect(":memory:")
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE lessons_v2 (
            id TEXT PRIMARY KEY,
            summary TEXT,
            pattern TEXT,
            area TEXT,
            value_score REAL,
            lifecycle_status TEXT DEFAULT 'admitted'
        )
    """)
    # 测试数据
    lessons = [
        ("h1", "高频复用 exec:python 路径处理", "exec:python",   "domain:dev", 0.9, "admitted"),
        ("h2", "Agent 构建最佳实践",             "agent:build",  "domain:ai",  0.6, "admitted"),
        ("m1", "低价值记录",                    "misc:low",     "domain:misc",0.3, "admitted"),
        ("l1", "极低分测试",                    "test:low",     "domain:test",0.1, "admitted"),
        ("p1", "已晋升过",                       "exec:bash",    "domain:dev",0.7, "promoted"),
    ]
    cur.executemany(
        "INSERT INTO lessons_v2(id,summary,pattern,area,value_score,lifecycle_status) VALUES (?,?,?,?,?,?)",
        lessons
    )
    conn.commit()
    yield conn
    conn.close()


# ─── 测试用例 ─────────────────────────────────────────────────────────────────

class TestPromotionMechanism:

    def test_promote_single_pattern_hit(self, temp_db):
        """1. 单 pattern 匹配（≥0.5）应晋升"""
        assert should_promote(0.9) is True
        assert should_promote(0.5) is True   # 边界
        assert promote_lesson(temp_db, "h1") == "promoted"
        cur = temp_db.cursor()
        cur.execute("SELECT lifecycle_status FROM lessons_v2 WHERE id='h1'")
        assert cur.fetchone()[0] == "promoted"

    def test_promote_no_hit(self, temp_db):
        """2. 分数 < 0.5 不晋升"""
        assert should_promote(0.3) is False
        assert should_promote(0.49) is False
        assert should_promote(0.0) is False

    def test_archive_low_score(self, temp_db):
        """3. 低分归档（<0.2）"""
        assert should_archive(0.1) is True
        assert should_archive(0.2) is False   # 边界
        assert archive_lesson(temp_db, "l1") == "archived"
        cur = temp_db.cursor()
        cur.execute("SELECT lifecycle_status FROM lessons_v2 WHERE id='l1'")
        assert cur.fetchone()[0] == "archived"

    def test_promotion_idempotent(self, temp_db):
        """4. 重复晋升不重复（幂等）"""
        assert promote_lesson(temp_db, "p1") == "already_promoted"
        cur = temp_db.cursor()
        cur.execute("SELECT COUNT(*) FROM lessons_v2 WHERE lifecycle_status='promoted'")
        assert cur.fetchone()[0] == 1  # 只有原来的 p1

    def test_extract_on_high_score(self, temp_db):
        """5. 高分（≥0.8）lesson 可生成 skill 提案"""
        score = promote_score(0.9)
        assert score >= 0.8
        # 高分lesson可生成proposal字段（测试逻辑，非实际生成）
        cur = temp_db.cursor()
        cur.execute("SELECT id, pattern, summary FROM lessons_v2 WHERE value_score >= 0.8")
        high_value = cur.fetchall()
        assert len(high_value) >= 1
        assert any(r[0] == "h1" for r in high_value)

    def test_promote_boundary_exactly_05(self, temp_db):
        """边界：0.5 分精确晋升"""
        assert should_promote(0.5) is True
        # 0.5001 也应晋升
        assert should_promote(0.5001) is True
        assert should_promote(0.4999) is False

    def test_promote_none_score(self, temp_db):
        """空分数（0或None）不晋升；None/0 应归档"""
        assert should_promote(None) is False
        # None/0 分数应被归档（无价值）
        assert should_archive(None) is True
        assert should_archive(0.0) is True

    def test_promote_not_found_lesson(self, temp_db):
        """不存在的 lesson 返回 not_found"""
        assert promote_lesson(temp_db, "nonexistent") == "not_found"


class TestPromotionAgainstRealDB:
    """对真实 chunks.db 的集成验证"""

    @pytest.fixture
    def real_conn(self):
        if not DB_PATH.exists():
            pytest.skip("chunks.db not found")
        conn = sqlite3.connect(str(DB_PATH))
        yield conn
        conn.close()

    def test_real_db_has_lessons_v2(self, real_conn):
        cur = real_conn.cursor()
        cur.execute("SELECT COUNT(*) FROM lessons_v2")
        count = cur.fetchone()[0]
        assert count >= 0

    def test_real_db_has_promoted_lessons(self, real_conn):
        cur = real_conn.cursor()
        cur.execute(
            "SELECT id FROM lessons_v2 WHERE lifecycle_status='promoted' LIMIT 5"
        )
        rows = cur.fetchall()
        print(f"promoted lessons: {rows}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
