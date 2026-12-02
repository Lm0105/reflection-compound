# 复盘模板集

> 本文件是 `reflection-compound` Skill 的引用资产。

---

## 完整复盘四步法模板

```markdown
## 项目复盘 · YYYY-MM-DD

### Step 1 · 上下文
- 今日日志: `memory/YYYY-MM-DD.md`
- 热实体: `memory/hot_entities.json`
- 跨会话检索: `lcm_grep "<关键词>"`

### Step 2 · 基本信息
- 项目名称：[名称]
- 项目类型：[小说续写 / 图像生成 / 文档撰写 / 系统搭建 / 其他]
- 授权方式：[一次性授权 / 分步指令]
- 开始 → 结束：[HH:MM → HH:MM] / 耗时 [X小时X分钟]
- 交付物：[文件路径 / 直接输出]
- 用户满意度：[✅满意 / ⚠️需修正 / ❌返工]

### Step 3 · 错误归因（无错跳过）
```
① 记录错误
   错误描述：[具体什么错了]
   发现时机：[用户反馈 / 助手自检 / 系统报错]
   影响范围：[轻度 / 中度 / 重度]

② 归因分析（4选1）
   □ 工具层：路径/参数/环境错误
   □ 执行层：用户指令理解偏差
   □ 流程层：步骤顺序或分工不合理
   □ 知识层：缺少相关领域知识

③ 补丁修复
   补丁类型：[SOUL.md / MEMORY.md / 新增Skill / 工具脚本]
   写入位置：[文件路径]
   具体修改：[一句话描述]

④ 验证确认
   同类任务测试：[通过 / 待用户验证]
```

### Step 4 · 经验沉淀

| 线 | 类型 | 写入目标 | 触发 |
|----|------|---------|------|
| A | 核心经验 | `MEMORY.md` | 用户纠正 / 踩坑 |
| B | trace | `experience_pool/traces/` | 子Agent协作 / 多步决策 |
| C | 专家知识 | `memory/experts/*.md` | 新领域知识 |
| **D** | **可复用教训** | **SQLite** | **任何可复用教训 / 工具怪癖** |

D线写入命令：
```powershell
python skills/reflection-compound/scripts/log_lesson.py --type learning --summary "..." --details "..." --pattern "project:key" --area "domain:xxx"
```

---

## 快速复盘模板（≤5分钟）

适用于：工具错误 / 单次用户反馈 / 小踩坑。

```markdown
## 快速复盘 · HH:MM

**错误**：___
**归因**：□工具 □执行 □流程 □知识
**补丁**：写入 [文件]
**下次注意**：___
**经验入MEMORY**：□是 □否
**D线入SQLite**：□是 □否（pattern: ___）
```

---

## 项目关闭三合一（强制）

| 步骤 | 操作 | 工具 |
|------|------|------|
| ① 写入 closed_tasks.json | 记录 id/name/cron_id/files/closed_at | edit JSON |
| ② 删除 cron 任务 | 若项目有 cron_id | `cron remove <cron_id>` |
| ③ 清理关联文件 | 删除 files 列表中的文件 | exec remove |

---

## 触发时机速查

| 场景 | 推荐模板 | 预计耗时 |
|------|---------|---------|
| 工具错误 / 单次用户反馈 | 快速复盘 | 2分钟 |
| 图像生成后用户修正 | 快速复盘 + 图像专用SOP | 2分钟 |
| 子Agent协作项目完成 | 完整复盘（Step1-4）| 15分钟 |
| 用户纠正（3次以上）| 完整复盘 + 归因 | 20分钟 |
| 月度自检 Cron 触发 | 系统级复盘 | 30分钟 |
