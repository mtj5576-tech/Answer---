# Answer Skill 契约规范与工作流手册

本文档定义 `answer` skill 的标准 JSON 数据契约、`answer_tool.py` CLI 接口规范，以及视频链接检索核验与内容质量自检标准。

---

## 1. JSON 数据契约

所有送入 `answer_tool.py` 校验与渲染的 JSON 文件必须采用 UTF-8 编码，顶层为对象，严格包含以下字段：

| 顶层字段 | 类型 | 必填与约束 | 说明 |
| --- | --- | --- | --- |
| `title` | `string` | 必填，非空 | 蒸馏卡片标题，直观概括任务或方法论主题 |
| `slug` | `string` | 必填，小写字母/数字/连字符 | 用于归档与检索的唯一标识，如 `rag-eval-workflow` |
| `what` | `object` | 必填 | 板块一：是什么（定位、胜负手与红线） |
| `how` | `object` | 必填 | 板块二：做什么（可迁移阶段 + 微演示 + 前沿捷径） |
| `why` | `object` | 必填 | 板块三：为什么（工具选型、二八清单、内行拷问、复用指令） |
| `glossary` | `array` | 必填，至少 2 条（建议 4~5 条） | 板块四：关键名词大白话解释 |
| `video_resources` | `array` | 必填，至少 1 条 | 板块五：核验后的视频教程直链或精准搜索直达链接 |

### 1.1 `what`（是什么）

| 字段 | 类型 | 写作要求 |
| --- | --- | --- |
| `domain` | `string` | 标明所属工程/业务子领域坐标，让小白知道自己站在地图哪一块 |
| `project_type` | `string` | 指出任务本质类型（如评测驱动优化、数据清洗流水线、接口集成） |
| `top15_edge` | `string` | 指出该领域前 15% 实践者最核心的拉开差距抓手 |
| `anti_cheat_redline` | `string` | 指出最常见的“自嗨式假成功”红线，明确什么行为绝对不能做 |

### 1.2 `how`（做什么）

#### `how.workflow_stages`（数组，3~6 项）

| 字段 | 类型 | 写作要求 |
| --- | --- | --- |
| `stage` | `string` | 简短阶段名（建议带序号或动词），可迁移到同类项目 |
| `goal` | `string` | 这一步唯一核心目标，一句话说透 |
| `artifact` | `string` | 这一步落盘的可验证交付物（文件、表格、指标报告等） |
| `pass_signal` | `string` | 可客观观测的过关标准，避免“效果更好”等模糊描述 |
| `demo` | `string` | **步骤微演示**：给出具体样本输入、关键操作和预期输出，1~2 句让小白秒懂 |

#### `how.modern_shortcuts`（数组，1~3 项）

| 字段 | 类型 | 写作要求 |
| --- | --- | --- |
| `name` | `string` | 前沿高杠杆方案名称 |
| `traditional` | `string` | 传统做法及痛点（慢、贵、主观、难复现等） |
| `modern` | `string` | 当代主流高杠杆做法 |
| `gain` | `string` | 带来的具体杠杆收益（效率、精度、可复现性） |

### 1.3 `why`（为什么）

| 字段 | 类型 | 约束与写作要求 |
| --- | --- | --- |
| `tool_choices` | `array` | 至少 1 条（建议 2~4 条），每项含 `tool`、`reason`、`risk_if_skipped` |
| `delegate_to_agent` | `array[string]` | 明确哪些机械、样板、批量执行类工作应放心外包给 Agent |
| `must_learn_20pct` | `array[string]` | 1~3 条，明确人类必须掌握的 20% 核心概念与决策点（防止被 AI 牵着走） |
| `expert_checks` | `array[string]` | **至少 2 条**内行验收拷问，用于检查方案真伪或反问 AI |
| `reusable_prompt` | `string` | 1 句高密度专家指令，换同类项目可直接复制给 Agent 复用 |

### 1.4 `glossary`（关键名词解释）

数组，至少 2 条（推荐 4~5 条），每项结构如下：

| 字段 | 类型 | 写作要求 |
| --- | --- | --- |
| `term` | `string` | 专业名词（中英文可并列，如 `Faithfulness（忠实度）`） |
| `plain_meaning` | `string` | 一句话大白话，用日常类比讲清，禁止套娃黑话 |
| `role_in_project` | `string` | 说明它在当前工作流中具体扮演什么角色 |

### 1.5 `video_resources`（推荐视频学习地址）

数组，至少 1 条，每项结构如下：

| 字段 | 类型 | 约束与写作要求 |
| --- | --- | --- |
| `title` | `string` | 视频推荐标题或搜索主题名 |
| `platform` | `string` | 平台名称，优先 `YouTube` 或 `Bilibili` |
| `kind` | `string` | 枚举值，仅允许 `direct_video` 或 `search_link` |
| `url` | `string` | 完整 `https://` URL；严禁编造或使用未解析的中转重定向链接 |
| `why_watch` | `string` | 明确指出“看什么重点、能解决什么卡点” |
| `verified` | `boolean` | 联网核验状态；手工初填时可置 `false`，交由 `verify-videos --write-back` 写回 |
| `verified_title` | `string` | 核验后从平台抓回的真实标题；未核验或 `search_link` 时可为空字符串 `""` |

---

## 2. `answer_tool.py` CLI 速查表

脚本路径固定为：`.agents/skills/answer/scripts/answer_tool.py`。

| 子命令 | 用法示例 | 核心作用 |
| --- | --- | --- |
| `template` | `python .agents/skills/answer/scripts/answer_tool.py template` | 输出标准 JSON 骨架，快速起步防漏字段 |
| `build-search-links` | `python .agents/skills/answer/scripts/answer_tool.py build-search-links --topic "RAG评测" --keywords "RAGAS,召回率"` | 生成规范编码的 B站 / YouTube 精准搜索直达链接（`kind: "search_link"`） |
| `verify-videos` | `python .agents/skills/answer/scripts/answer_tool.py verify-videos draft.json --write-back` | 联网校验 YouTube (oEmbed) / Bilibili (公开接口) / 网页可达性，写回 `verified` 与 `verified_title` |
| `validate` | `python .agents/skills/answer/scripts/answer_tool.py validate draft.json --strict` | 校验字段完整性与类型约束；`--strict` 模式下强制拦截 `verified: false` 的 `direct_video` |
| `render` | `python .agents/skills/answer/scripts/answer_tool.py render draft.json` | 确定性渲染最终 Markdown 蒸馏卡片 |
| `archive` | `python .agents/skills/answer/scripts/answer_tool.py archive draft.json` | 将通过校验的工作流 JSON 归档沉淀，便于后续复用 |
| `list` | `python .agents/skills/answer/scripts/answer_tool.py list` | 列出已归档的历史工作流列表 |

---

## 3. 端到端标准工作流与视频核验策略

### 3.1 标准执行顺序

```text
搜索真实视频 / 生成兜底搜索链
        │
        ▼
填写完整 JSON（对齐契约）
        │
        ▼
verify-videos <json> --write-back   ──► 若某条 direct_video 校验失败
        │                                 └─► 替换为其他真实直链，或降级为 search_link
        ▼
validate <json> --strict            ──► 必须 0 错误通过
        │
        ▼
render <json>                       ──► 输出最终 Markdown 蒸馏卡片
        │
        ▼
archive <json>（按需沉淀）
```

### 3.2 视频检索与核验 SOP

1. **优先检索真实直链**：使用 Firecrawl 搜索或 `search_web` 定位真实存在的 B站 / YouTube 教程。若搜索返回 Google Grounding 等中转重定向 URL，必须先解析 `Location` 头得到真实视频地址（如 `https://www.youtube.com/watch?v=...`）。
2. **禁止脑补与凑数**：绝不允许根据记忆填写 `BV...` 或 `watch?v=...`。宁可给一条精准的 `search_link`，也绝不给一条打不开或张冠李戴的 `direct_video`。
3. **应对平台风控与网络受限**：
   - YouTube oEmbed（`https://www.youtube.com/oembed?url=...&format=json`）通常在代理环境下非常稳定，优先作为中文/英文优质视频的核验通道。
   - Bilibili 公开接口在无登录态或部分代理 IP 下可能返回 `HTTP 412` 风控错误。若 `verify-videos` 报告 B站直链无法核验，不要强行保留 `direct_video`，直接运行 `build-search-links` 生成 B站精准搜索链接（`kind: "search_link"`）作为中文学习兜底。
4. **严格模式门禁**：在 `validate --strict` 下，所有 `kind == "direct_video"` 的条目必须满足 `verified == true`；`kind == "search_link"` 作为合规兜底项放行。

---

## 4. 内容质量自检清单（反空话指南）

提交 `render` 前快速核对以下 5 条：

- **微演示是否具体到“有数、有例、有结果”**？
  - 差：`demo: "运行评估脚本检查效果"`
  - 好：`demo: "输入问句'差旅住宿上限是多少'，检索返回 3 段切片，发现第 1 段是餐补规则而非住宿标准，Context Precision 记为 0.33"`
- **前沿捷径是否真有代差**？每条 `modern_shortcuts` 必须点出“老办法费在哪、新办法省在哪”，而不是堆名词。
- **二八清单是否真能减负**？`delegate_to_agent` 装执行与样板，`must_learn_20pct` 只留高杠杆判断与验收能力。
- **内行拷问是否够毒辣**？好的 `expert_checks` 能一眼抓出“用训练集自测”“只报平均分掩盖致命坏例”“检索和生成混为一谈”等假繁荣。
- **名词解释是否说人话**？把 `plain_meaning` 念给完全不懂技术的人听，3 秒内听不懂就重写。
