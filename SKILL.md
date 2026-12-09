---
name: answer
description: >-
  仅在用户显式调用时激活（如提及“用 answer”“调用 answer”“附带 answer 蒸馏”或明确要求“是什么/做什么/为什么”工作流拆解），严禁在常规任务中自动触发。
  遵循零干涉原则：先完成用户主任务，再在回复末尾蒸馏出陌生领域的小白进阶版可复用工作流，包含“是什么、做什么（含步骤微演示与前沿高杠杆方案）、为什么（含选型、二八清单、内行验收与复用指令）、关键名词解释、核验后的推荐视频学习地址”，帮助人机协同达到领域前 15% 水准。
---

# Answer：小白进阶工作流蒸馏器

## 1. 触发边界与零干涉原则

- **显式触发 only**：只有当用户明确点名 `answer`（如“用 answer 总结”“调用 answer”“附带 answer 蒸馏”）或明确要求按“是什么 / 做什么 / 为什么 + 名词 + 视频”结构拆解可复用工作流时，才执行本技能。常规开发、问答、排障场景一律**不得**主动触发。
- **零干涉执行顺序**：
  - 若当前包含实际交付任务（写代码、修 Bug、配置环境、数据分析等），**先 100% 完成主任务**，绝不在中途插入教学或拖慢执行；主任务交付完毕后，在回复末尾追加 `answer` 蒸馏卡片。
  - 若用户纯咨询陌生领域或只要求复盘刚完成的任务，直接生成蒸馏卡片。
- **目标水位**：不写百科泛谈，只蒸馏可迁移的工程工作流，让新手借助 Agent 协作也能稳定达到该领域**前 15% 实操水准**。

## 2. 双通道执行模式

### 模式 A：代码化固定通道（默认推荐）

凡需要完整五板块蒸馏（尤其含视频推荐）时，必须通过确定性脚本流水线生成，防止漏项和幻觉 URL：

1. **导出骨架（按需）**：需要快速确认 JSON 结构时运行：
   ```bash
   python .agents/skills/answer/scripts/answer_tool.py template
   ```
2. **查证真实视频资源（严禁编造 URL）**：
   - 优先使用 Firecrawl 搜索或 `search_web` 检索真实、高赞的 Bilibili / YouTube 教程直链。若搜索工具返回中转重定向链接，先解析出真实的 `youtube.com/watch?v=...` 或 `bilibili.com/video/BV...` 地址。
   - **禁止凭训练记忆拼凑任何视频 ID 或链接**。
   - 若外网受限、目标平台触发风控（如 B站接口返回 412）或找不到高质直链，立即用脚本生成精准搜索兜底链接：
     ```bash
     python .agents/skills/answer/scripts/answer_tool.py build-search-links --topic "<主题>" --keywords "关键词1,关键词2"
     ```
3. **填写标准 JSON**：将蒸馏结果写入临时 JSON 文件（如工作区临时路径或约定归档草稿路径），字段严格遵守 [references/schema-and-workflow.md](./references/schema-and-workflow.md)，完整写法可参照 [examples/sample-rag-eval.json](./examples/sample-rag-eval.json)。
4. **并发联网核验视频并写回**：
   ```bash
   python .agents/skills/answer/scripts/answer_tool.py verify-videos <json_path> --workers 4 --write-back
   ```
   - 脚本支持 `--workers <N>` 并发通过 YouTube oEmbed / Bilibili 公开接口 / 网页探测核验链接，并回写 `verified` 与 `verified_title`；失败项会附带 `error_category` 分类便于快速定位原因。
   - 若某条 `direct_video` 核验失败（404、下架、风控限流不可验等），**必须移除或降级为 `build-search-links` 生成的 `search_link`**，不得带病保留。
5. **严格契约校验**：
   ```bash
   python .agents/skills/answer/scripts/answer_tool.py validate <json_path> --strict
   ```
   - `--strict` 模式会拦截缺字段、数量不足，以及任何 `verified != true` 的 `direct_video`。未通过前不得渲染输出。
6. **确定性渲染输出（可选流程图）**：
   ```bash
   python .agents/skills/answer/scripts/answer_tool.py render <json_path> --strict --include-diagram
   ```
   - 传入 `--include-diagram` 会在“二、做什么”中自动生成确定性 Mermaid 工作流流程图（不加该参数则输出纯文字版）。将渲染出的 Markdown 蒸馏卡片直接附在回复末尾（或作为完整回复输出）。
7. **归档与复用（按需）**：用户希望沉淀该工作流以便日后查阅时运行：
   ```bash
   python .agents/skills/answer/scripts/answer_tool.py archive <json_path>
   python .agents/skills/answer/scripts/answer_tool.py list
   ```

### 模式 B：快速通道（仅限极简追问或无脚本运行环境）

仅在无法执行 Python 脚本，或用户明确要求“口头简版不跑脚本”时使用：

- 仍须完整覆盖五大板块（是什么 / 做什么 / 为什么 / 关键名词解释 / 推荐视频学习地址），不得省略步骤微演示和内行验收拷问。
- **视频链接红线不变**：快速通道禁止凭记忆手写 `direct_video`；只能给出刚通过搜索核实可访问的真实链接，或直接提供 B站 / YouTube 精准关键词搜索直达链接并标注“搜索直达”。

## 3. 五大固定板块写作标准

编写 JSON 字段时，严守以下密度与直观度要求（详见 [references/schema-and-workflow.md](./references/schema-and-workflow.md)）：

1. **是什么（`what`）**
   - `domain`：一句话标清它属于哪个学科/工程子领域，不堆砌黑话。
   - `project_type`：定性这是哪类问题（如评测驱动优化、ETL 流水线、状态机编排）。
   - `top15_edge`：点破前 15% 从业者与普通人拉开差距的 1~2 个真正胜负手。
   - `anti_cheat_redline`：写出新手最容易自欺欺人的“假过关”红线。
2. **做什么（`how`）**
   - `workflow_stages`（3~6 个可迁移阶段）：每阶段必须含 `stage`、`goal`、`artifact`（具体产出物）、`pass_signal`（可观测的过关信号）以及 **`demo`（步骤微演示）**。
   - **`demo` 写法要求**：用 1~2 句给出具体输入 -> 具体动作 -> 具体输出样例，让小白看一眼就懂这一步真实长什么样，禁止写“执行相关处理”这类空话。
   - `modern_shortcuts`（1~3 个前沿高杠杆方案）：明确对比 `traditional`（老办法为什么慢/笨）、`modern`（新做法怎么做）和 `gain`（真实省下的时间或提升的质量）。
3. **为什么（`why`）**
   - `tool_choices`：只讲最关键的 2~4 个工具/框架，每条说明 `reason` 与 `risk_if_skipped`（跳过它会踩什么具体坑）。
   - `delegate_to_agent` 与 `must_learn_20pct`：贯彻二八分工——哪些重复/机械/样板活交给 Agent，哪 20% 决定成败的判断力必须人类自己掌握。
   - `expert_checks`（至少 2 条）：给用户可以直接拿去反问 AI 或审阅交付物的犀利问题，一问就能戳穿敷衍方案。
   - `reusable_prompt`：1 句结构紧凑、下次换个类似项目也能直接复制使用的专家级指令。
4. **关键名词解释（`glossary`）**
   - 至少 2 条（推荐 4~5 条），挑出本工作流中最卡小白理解的核心术语。
   - 每条必须包含 `term`、`plain_meaning`（一句话生活化大白话，禁止用另一个术语解释术语）、`role_in_project`（它在当前任务中具体干嘛）。
5. **推荐视频学习地址（`video_resources`）**
   - 优先 1~2 条核验通过的 `direct_video` + 清晰 `why_watch`（告诉用户重点看哪一节、学什么思路，而不是泛泛说“讲得很好”）。
   - 可选填写 `timestamps`（关键章节时间点与标题，如 `{ "time": "03:15", "label": "..." }`），但**严禁凭空臆造章节时间戳**——仅在从原视频简介或公开章节列表核实到真实时间点时才填写，否则省略该字段。
   - 建议补充或兜底 1 条 `search_link`，确保跨网络环境始终有可用入口。

## 4. 配套资源索引

- 核心 CLI 工具：[scripts/answer_tool.py](./scripts/answer_tool.py)
- 完整 JSON 契约、CLI 参数与核验规范：[references/schema-and-workflow.md](./references/schema-and-workflow.md)
- 跨领域精选示例：
  - **RAG 知识库自动化评测与调优**：[sample-rag-eval.json](./examples/sample-rag-eval.json) | [成品卡片](./examples/sample-rag-eval.md)
  - **后端高并发接口压测与性能瓶颈调优**：[sample-backend-load-test.json](./examples/sample-backend-load-test.json) | [成品卡片](./examples/sample-backend-load-test.md)
  - **前端首屏加载与 Core Web Vitals (LCP) 优化**：[sample-frontend-lcp-perf.json](./examples/sample-frontend-lcp-perf.json) | [成品卡片](./examples/sample-frontend-lcp-perf.md)
