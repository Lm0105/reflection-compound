# 经验沉淀路由表

> 来源：`projects/sop/经验沉淀机制SOP.md`（规范源）  
> 本文件是 `reflection-compound` Skill 的引用资产，不可单独修改；规范更新时同步同步。

---

## 写入路由总表

| 内容类型 | 权威目标 | 写入方式 |
|---------|---------|---------|
| 高频事实 / 偏好 / 系统状态 | `MEMORY.md` / `USER.md` | 助手直接编辑（自动脱敏） |
| **可复用教训 / 工具怪癖 / 踩坑** | **self-improving-compound SQLite**（`learning/memory_tree/chunks.db`） | `log_lesson.py`（先 search 去重，再写入） |
| 实体提及（人物/组织/产品） | `memory/entity_store.json` + `entity_knowledge_store.json` | `entity_scoring.py record-name` |
| 专家领域知识 | `memory/experts/*.md` | 助手写入（brain-first lookup 后 enrich） |
| 原始决策 trace（子Agent协作/多步） | `experience_pool/traces/` | `experience_pool/manager.py --action record`（**原始池，每日 02:00 cron 蒸馏入 SQLite**） |
| 当日事件流水 | `memory/YYYY-MM-DD.md` | 每日日志（Event 规范） |

---

## 三套 store 职责边界

| 存储 | 职责 | 禁止行为 |
|------|------|---------|
| `entity_store.json` + `entity_knowledge_store.json` | 实体（人名/组织/产品/地点） | 直接改 JSON，须经 `entity_scoring.py` |
| `memory/experts/*.md` | 专家领域知识 | 与 compound SQLite 混写 |
| **self-improving-compound SQLite** | **可复用执行教训 / 工具怪癖** | 仅写一份不进 SQLite（须双写 D 线） |

---

## 每日 cron 编排（入口 C · 条件记忆维护 f57fa91f）

```
1. python memory/entity_scoring.py decay          # 久未访问实体频率衰减
2. python memory/maintain_hot_entities.py          # 更新 hot_entities.json
3. python experience_pool/manager.py --action retrieve --query "<近期主题>"  # 读原始trace
   → 对高价值 trace 调用 log_lesson.py 蒸馏入 SQLite
4. 回复 HEARTBEAT_OK
```

---

## 禁止事项

- ❌ 教训只在 `experience_pool` 写一份（必须同步入 SQLite 接受审计）
- ❌ 手动直接改 `entity_knowledge_store.json`（须经 `entity_scoring.py`）
- ❌ 在 `memory/reflections/`（已废弃路径）写入
