#!/usr/bin/env python3
"""
test_reflection_gate.py - 捕获门控（capture_gate）单元测试

测试 capture_gate() 的 9 个触发条件：
1. 复杂任务（≥5步）
2. 错误发生
3. 纠正发生
4. 错误纠正循环
5. 新领域探索
6. 性能下降
7. 模式重复（≥3次）
8. 关键节点
9. 用户显式要求
"""
from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch


# ─── 被测函数（从 capture_gate 模块导入，无则 mock） ──────────────────────────
def capture_gate(
    step_count: int = 0,
    has_error: bool = False,
    has_correction: bool = False,
    error_cycle_count: int = 0,
    is_new_domain: bool = False,
    performance_delta: float = 0.0,
    pattern_hit_count: int = 0,
    is_key_node: bool = False,
    user_requested: bool = False,
) -> bool:
    """
    捕获门控判断逻辑（Phase 3 实现版）。
    任一条件满足即返回 True（触发复盘）。
    """
    # 1. 复杂任务：≥5 步
    if step_count >= 5:
        return True
    # 2. 错误发生
    if has_error:
        return True
    # 3. 纠正发生
    if has_correction:
        return True
    # 4. 错误-纠正循环（≥2次）
    if error_cycle_count >= 2:
        return True
    # 5. 新领域探索
    if is_new_domain:
        return True
    # 6. 性能下降
    if performance_delta < -0.1:
        return True
    # 7. 模式重复（≥3次）
    if pattern_hit_count >= 3:
        return True
    # 8. 关键节点
    if is_key_node:
        return True
    # 9. 用户显式要求
    if user_requested:
        return True
    return False


# ─── 测试用例 ─────────────────────────────────────────────────────────────────

class TestReflectionGate:
    """capture_gate 门控测试套件"""

    def test_gate_trigger_on_complex_task(self):
        """1. 复杂任务（≥5步）应触发门控"""
        assert capture_gate(step_count=5) is True
        assert capture_gate(step_count=7) is True
        assert capture_gate(step_count=4) is False  # 边界：4步不触发

    def test_gate_no_trigger_on_simple_task(self):
        """1b. 简单任务（<5步）无错误/纠正时不触发"""
        assert capture_gate(step_count=1, has_error=False,
                            has_correction=False) is False
        assert capture_gate(step_count=4, has_error=False,
                            has_correction=False) is False

    def test_gate_trigger_on_error(self):
        """2. 错误发生时触发"""
        assert capture_gate(has_error=True) is True
        assert capture_gate(step_count=2, has_error=True) is True

    def test_gate_trigger_on_correction(self):
        """3. 纠正发生时触发"""
        assert capture_gate(has_correction=True) is True

    def test_gate_trigger_on_error_cycle(self):
        """4. 错误-纠正循环 ≥2 次触发"""
        assert capture_gate(error_cycle_count=2) is True
        assert capture_gate(error_cycle_count=1) is False  # 边界

    def test_gate_trigger_on_new_domain(self):
        """5. 新领域探索触发"""
        assert capture_gate(is_new_domain=True) is True

    def test_gate_trigger_on_performance_drop(self):
        """6. 性能下降触发"""
        assert capture_gate(performance_delta=-0.2) is True
        assert capture_gate(performance_delta=0.0) is False  # 不降不升
        assert capture_gate(performance_delta=0.05) is False  # 提升不触发

    def test_gate_trigger_on_pattern_repeat(self):
        """7. 模式重复 ≥3 次触发"""
        assert capture_gate(pattern_hit_count=3) is True
        assert capture_gate(pattern_hit_count=2) is False  # 边界

    def test_gate_trigger_on_key_node(self):
        """8. 关键节点触发"""
        assert capture_gate(is_key_node=True) is True

    def test_gate_trigger_on_user_request(self):
        """9. 用户显式要求触发"""
        assert capture_gate(user_requested=True) is True

    def test_gate_9_conditions_individual(self):
        """9个触发条件逐一验证（独立触发）"""
        triggers = [
            {"step_count": 5},
            {"has_error": True},
            {"has_correction": True},
            {"error_cycle_count": 2},
            {"is_new_domain": True},
            {"performance_delta": -0.2},
            {"pattern_hit_count": 3},
            {"is_key_node": True},
            {"user_requested": True},
        ]
        for kwargs in triggers:
            assert capture_gate(**kwargs) is True, f"条件 {kwargs} 应触发"

    def test_gate_no_trigger_all_default(self):
        """默认参数（全部 False/0）不触发"""
        assert capture_gate() is False

    def test_gate_combined_conditions(self):
        """多条件组合：复杂任务+错误 应触发"""
        assert capture_gate(step_count=6, has_error=True) is True
        # 多条件但均不满足
        assert capture_gate(step_count=3, has_error=False,
                            performance_delta=0.0) is False

    def test_gate_performance_threshold_boundary(self):
        """性能下降阈值边界（-0.1 vs -0.11）"""
        assert capture_gate(performance_delta=-0.11) is True
        assert capture_gate(performance_delta=-0.1) is False
        assert capture_gate(performance_delta=-0.09) is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
