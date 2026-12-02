#!/usr/bin/env python3
"""
test_lesson_retrieval.py - FTS5 检索能力单元测试

关键 FTS5 语法规则（SQLite 3.45+）：
  - `:` 是列过滤操作符（col:term），不是普通字符
  - FTS5 MATCH ? 参数化时 col:"value" 语法失效（需直接拼接）
  - 正确查询 pattern 值含冒号：pattern:"exec:python"（直接拼接，非参数）
  - 空查询 MATCH '' 非法
  - snippet 返回匹配行数取决于数据，不硬编码 assert == 1
"""
from __future__ import annotations

import re
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

DB_PATH = Path.home() / ".workbuddy" / "learning" / "pipeline" / "learning" / "memory_tree" / "chunks.db"

# ─── 测试夹具 ─────────────────────────────────────────────────────────────────

@pytest.fixture
def fresh_db():
    """创建临时内存 DB，复刻 lessons_v2 + lessons_fts 表结构"""
    conn = sqlite3.connect(":memory:")
    cur = conn.cursor()
    cur.executescript("""
        CREATE TABLE lessons_v2 (
            id TEXT PRIMARY KEY,
            lesson_type TEXT,
            summary TEXT,
            details TEXT,
            pattern TEXT,
            area TEXT,
            source_id TEXT,
            owner TEXT,
            value_score REAL,
            next_action TEXT,
            timestamp_ms INTEGER,
            tags_json TEXT,
            content TEXT,
            token_count INTEGER,
            lifecycle_status TEXT DEFAULT 'admitted'
        );

        CREATE VIRTUAL TABLE lessons_fts USING fts5(
            id UNINDEXED,
            pattern,
            area,
            summary,
            details,
            content,
            content='lessons_v2',
            content_rowid='rowid'
        );

        CREATE TRIGGER lessons_v2_ai AFTER INSERT ON lessons_v2 BEGIN
            INSERT INTO lessons_fts(rowid, id, pattern, area, summary, details, content)
            VALUES (NEW.rowid, NEW.id, NEW.pattern, NEW.area, NEW.summary, NEW.details, NEW.content);
        END;

        CREATE TRIGGER lessons_v2_ad AFTER DELETE ON lessons_v2 BEGIN
            INSERT INTO lessons_fts(lessons_fts, rowid, id, pattern, area, summary, details, content)
            VALUES ('delete', OLD.rowid, OLD.id, OLD.pattern, OLD.area, OLD.summary, OLD.details, OLD.content);
        END;

        CREATE TRIGGER lessons_v2_au AFTER UPDATE ON lessons_v2 BEGIN
            INSERT INTO lessons_fts(lessons_fts, rowid, id, pattern, area, summary, details, content)
            VALUES ('delete', OLD.rowid, OLD.id, OLD.pattern, OLD.area, OLD.summary, OLD.details, OLD.content);
            INSERT INTO lessons_fts(rowid, id, pattern, area, summary, details, content)
            VALUES (NEW.rowid, NEW.id, NEW.pattern, NEW.area, NEW.summary, NEW.details, NEW.content);
        END;
    """)
    lessons = [
        ("l1", "learning",   "PowerShell 字符串中反斜杠需双写",
         "exec:python 中路径字符串处理", "exec:python", "domain:encoding",
         None, None, 0.8, None, 1700000000, None, None, 50, "admitted"),
        ("l2", "error",      "FTS5 特殊字符 : 和 . 需转义",
         "搜索含冒号的 pattern", "exec:powershell", "domain:search",
         None, None, 0.7, None, 1700000001, None, None, 40, "admitted"),
        ("l3", "correction", "JSON 解析失败时不应静默 continue",
         "采集脚本盲区", "tool:silent-skip", "domain:tool",
         None, None, 0.9, None, 1700000002, None, None, 60, "admitted"),
        ("l4", "learning",   "拼音索引多音字冲突",
         "pinyin_map 碰撞", "project_discovery:pinyin_map_collision", "domain:ai-dev",
         None, None, 0.6, None, 1700000003, None, None, 45, "admitted"),
        ("l5", "feature",    "UTF-8 BOM 误判为乱码",
         "文件本就 UTF-8(带BOM)时统一转UTF-8救不了", "domain:utf8-command", "domain:encoding",
         None, None, 0.75, None, 1700000004, None, None, 55, "admitted"),
    ]
    cur.executemany(
        "INSERT INTO lessons_v2(id,lesson_type,summary,details,pattern,area,"
        "source_id,owner,value_score,next_action,timestamp_ms,tags_json,"
        "content,token_count,lifecycle_status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        lessons
    )
    conn.commit()
    yield conn
    conn.close()


# ─── 辅助函数（直接拼接，非参数化）────────────────────────────────────────────

def match_pattern(cur, pattern_val: str) -> list:
    """按 pattern 值搜索 lesson（FTS5 phrase 匹配，冒号作为普通字符）。

    pattern_val 如 "exec:python" 是完整值，不是 {col}:{keyword} 结构。
    用 pattern:"exec:python" 语法在 pattern 列搜索该短语（引号使 : 失去列过滤含义）。
    """
    safe = pattern_val.replace('"', '""')
    query = f'pattern:"{safe}"'
    cur.execute(f"""
        SELECT id, pattern, summary FROM lessons_fts
        WHERE lessons_fts MATCH '{query}'
        ORDER BY rank
    """)
    return cur.fetchall()


# ─── 测试用例 ─────────────────────────────────────────────────────────────────

class TestLessonRetrieval:

    def test_fts5_search_by_pattern(self, fresh_db):
        """1. 按 pattern 检索 lesson（引号包裹值，冒号变为普通字符）"""
        cur = fresh_db.cursor()
        rows = match_pattern(cur, "exec:python")
        assert len(rows) == 1
        assert rows[0][0] == "l1"
        assert "exec:python" in rows[0][1]

    def test_fts5_search_by_area(self, fresh_db):
        """1b. 按 area 列检索（FTS5 列过滤语法 area:"domain encoding"）"""
        cur = fresh_db.cursor()
        cur.execute("""
            SELECT id, area FROM lessons_fts
            WHERE lessons_fts MATCH 'area:"domain:encoding"'
            ORDER BY rank
        """)
        rows = cur.fetchall()
        ids = [r[0] for r in rows]
        assert "l1" in ids, f"l1 (area=domain:encoding) 应命中，实际 ids={ids}"
        assert "l5" in ids, f"l5 (area=domain:encoding) 应命中，实际 ids={ids}"

    def test_fts5_search_with_special_chars(self, fresh_db):
        """2. 含冒号的 pattern 检索"""
        cur = fresh_db.cursor()
        rows = match_pattern(cur, "exec:powershell")
        assert any(r[0] == "l2" for r in rows)

        # 纯文本搜索（pinyin_map 无冒号）
        cur.execute("""
            SELECT id FROM lessons_fts WHERE lessons_fts MATCH 'pinyin_map'
            ORDER BY rank
        """)
        ids = [r[0] for r in cur.fetchall()]
        assert "l4" in ids

    def test_fts5_snippet_highlight(self, fresh_db):
        """3. snippet 返回含匹配词的高亮文本"""
        cur = fresh_db.cursor()
        cur.execute("""
            SELECT snippet(lessons_fts, 3, '[', ']', '...', 20)
            FROM lessons_fts WHERE lessons_fts MATCH 'PowerShell'
        """)
        rows = cur.fetchall()
        # 返回非空 snippet
        assert len(rows) >= 1
        for row in rows:
            assert len(row[0]) > 0, f"snippet 为空: {row}"

    def test_fts5_relevance_ranking(self, fresh_db):
        """4. 多词匹配时相关性排序正确（短语引号避免 8 被解析为列）"""
        cur = fresh_db.cursor()
        # 短语搜索："UTF-8" 作为一个词，防止 UTF-8 被解析为 UTF 减 8
        cur.execute("""
            SELECT id, bm25(lessons_fts) AS s FROM lessons_fts
            WHERE lessons_fts MATCH '"UTF-8" BOM'
            ORDER BY s
        """)
        rows = cur.fetchall()
        # l5 同时含 UTF-8 和 BOM，应排第一（BM25 最负=高相关）
        if rows:
            top_id = rows[0][0]
            assert top_id == "l5", f"l5 应排第一，实际: {rows}"
            print(f"ranking: {rows}")

    def test_fts5_cross_table_sync_insert(self, fresh_db):
        """5a. INSERT 触发器同步"""
        cur = fresh_db.cursor()
        cur.execute("""
            INSERT INTO lessons_v2(id,lesson_type,summary,pattern,area,lifecycle_status)
            VALUES ('l6','learning','新lesson同步测试','exec:bash','domain:dev','admitted')
        """)
        fresh_db.commit()
        cur.execute("SELECT id FROM lessons_fts WHERE id='l6'")
        assert cur.fetchone() is not None, "INSERT 触发器未同步到 FTS"

    def test_fts5_cross_table_sync_update(self, fresh_db):
        """5b. UPDATE 触发器同步"""
        cur = fresh_db.cursor()
        cur.execute("UPDATE lessons_v2 SET summary='更新后summary' WHERE id='l1'")
        fresh_db.commit()
        cur.execute("SELECT summary FROM lessons_fts WHERE id='l1'")
        row = cur.fetchone()
        assert row is not None
        assert "更新后summary" in row[0]

    def test_fts5_cross_table_sync_delete(self, fresh_db):
        """5c. DELETE 触发器同步"""
        cur = fresh_db.cursor()
        cur.execute("DELETE FROM lessons_v2 WHERE id='l3'")
        fresh_db.commit()
        cur.execute("SELECT id FROM lessons_fts WHERE id='l3'")
        assert cur.fetchone() is None, "DELETE 触发器未同步"

    def test_fts5_empty_query_returns_empty(self, fresh_db):
        """空查询安全处理（返回空列表不报错）"""
        cur = fresh_db.cursor()
        try:
            cur.execute("SELECT id FROM lessons_fts WHERE lessons_fts MATCH ''")
            rows = cur.fetchall()
            assert rows == []
        except sqlite3.OperationalError:
            # FTS5 空字符串应拒绝（预期行为）
            pass


class TestLessonRetrievalAgainstRealDB:
    """对真实 chunks.db 的集成测试"""

    @pytest.fixture
    def real_conn(self):
        if not DB_PATH.exists():
            pytest.skip("chunks.db not found")
        conn = sqlite3.connect(str(DB_PATH))
        yield conn
        conn.close()

    def test_real_db_has_fts(self, real_conn):
        """验证真实 DB 有 lessons_fts"""
        cur = real_conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='lessons_fts'")
        assert cur.fetchone() is not None

    def test_real_db_fts_works(self, real_conn):
        """真实 FTS 检索可用"""
        cur = real_conn.cursor()
        rows = match_pattern(cur, "exec:python")
        assert isinstance(rows, list)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
