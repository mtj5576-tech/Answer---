# Answer — Pluggable AI Agent Workflow Distiller

[中文说明](#中文说明) | [English](#english)

> **中文一句话介绍**：零干涉、按需触发的 AI Agent 可插拔技能。在不拖慢主任务干活速度的前提下，于回复末尾蒸馏出陌生领域「小白进阶版」可复用工作流，并通过零依赖 Python 确定性脚本锁死结构防漏、步骤微演示、大白话名词解释与真实视频学习链接核验，帮助人机协同快速达到目标领域前 15% 实操水准。
>
> **One-line Summary**: A zero-interference, on-demand pluggable AI Agent skill that distills beginner-to-top-15% reusable domain workflows at the end of a task—backed by a zero-dependency Python CLI enforcing strict schema validation, concrete step micro-demos, plain-language glossaries, and real HTTP/oEmbed video URL verification.

---

## 中文说明

### 为什么需要 Answer？

在陌生专业领域与 AI Agent 协作处理复杂项目或评测任务时，常见四个断层：

1. **跑分失准与假达标**：不熟悉该领域的核心胜负手，容易被表面指标或 Happy Path 跑分误导，上线即翻车。
2. **规则拖慢日常节奏**：把长篇大论写进常驻规则（Always-on Rules），导致改一行代码也要走繁琐流程，最终弃用。
3. **只交付代码不沉淀认知**：Agent 干完活后，用户依然不知道下次遇到同类项目该如何拆解、验收和提问。
4. **学习资料链接幻觉**：大模型凭记忆推荐的 YouTube / B站视频 URL 大量失效、404 或张冠李戴。

**Answer** 采用 **“LLM 语义提炼 + 确定性代码护栏”** 的混合架构解决上述问题：

- **零干涉与显式触发**：仅在你明确点名调用 `answer` 时按需加载（渐进式披露），绝不打断主任务执行；先 100% 完成主任务，再在末尾追加蒸馏卡片。
- **瞄准领域前 15% 人机协同水准**：不写百科泛谈，聚焦拉开前 50% 与前 15% 差距的高杠杆认知——真实胜负手、可迁移工作流、二八学习边界与内行验收拷问。
- **关键机制代码化固定**：由纯 Python 3.10+ 标准库 CLI（`scripts/answer_tool.py`）硬性执行契约校验、视频链接联网核验、确定性 Markdown 渲染与历史归档。

### 固定五板块输出结构

每次通过代码化通道生成的蒸馏卡片，均严格包含以下五大板块（可查看完整成品示例：[examples/sample-rag-eval.md](./examples/sample-rag-eval.md)）：

| 板块 | 核心内容 | 解决什么问题 |
| --- | --- | --- |
| **一、是什么** | 所属专业领域、项目定性、前 50% vs 前 15% 胜负手、防骗红线 | 建立领域坐标，提前识别虚假跑分与“自嗨式过关” |
| **二、做什么** | 3~6 个可迁移工作流阶段（含每步具体**步骤微演示 `demo`**）+ 1~3 个前沿高杠杆方案对比传统笨办法 | 沉淀换个同类项目也能复用的实战 SOP，享受现代工具链代差 |
| **三、为什么** | 核心工具选型逻辑与跳过风险、二八学习清单（80% 外包给 Agent / 20% 人类必学）、>=2 条内行验收拷问、1 句专家复用指令 | 听懂技术取舍，拿到能直接反问并检验 Agent 产出质量的照妖镜 |
| **四、关键名词解释** | 核心专业术语 + 一句话生活化大白话 + 在本项目中的具体作用 | 扫除陌生领域黑话障碍，3 秒看懂关键概念 |
| **五、推荐视频学习地址** | 经脚本核验的真实教学视频直链（YouTube oEmbed / B站接口探测）+ 观看重点；遇风控自动降级为平台精准搜索直达链 | 提供真实可点、直击卡点的视频学习入口，彻底封杀编造死链 |

### 代码化确定性护栏（`scripts/answer_tool.py`）

零第三方依赖（仅需 Python 3.10+ 标准库），内置 7 个 CLI 子命令与 20 项离线单元测试：

```bash
# 1. 导出标准 JSON 契约骨架
python scripts/answer_tool.py template --output draft.json

# 2. 为陌生主题生成合规的 B站 / YouTube / GitHub 精准检索兜底条目
python scripts/answer_tool.py build-search-links --topic "RAG 评测" --keywords "RAGAS,召回率"

# 3. 联网核验视频直链（YouTube oEmbed / Bilibili API / 网页标题），自动回写 verified 与真实标题
python scripts/answer_tool.py verify-videos draft.json --write-back

# 4. 严格契约校验（--strict 会直接拦截缺字段、数量越界或未经核验的 direct_video 链接）
python scripts/answer_tool.py validate draft.json --strict

# 5. 确定性渲染为固定五板块 Markdown 蒸馏卡片
python scripts/answer_tool.py render draft.json --strict --output distilled.md

# 6. 归档沉淀工作流并查询历史索引
python scripts/answer_tool.py archive draft.json --strict
python scripts/answer_tool.py list
```

### 快速安装与使用

#### 作为 Antigravity / AI Agent 工作区 Skill 安装

直接将本仓库克隆到项目的 `.agents/skills/answer` 目录即可即插即用：

```bash
git clone https://github.com/mtj5576-tech/Answer.git .agents/skills/answer
```

平时正常向 Agent 提需求时，本技能完全静默；当你希望在任务末尾顺带蒸馏工作流与学习资料时，在提问中显式触发即可：

- “帮我优化这个检索管道，完成后**附带用 answer 蒸馏**”
- “**调用 answer 技能**，拆解这个陌生领域的实战工作流”

#### 运行本地单元测试

```bash
python -m unittest discover -s scripts -v
```

### 仓库结构

```text
Answer/
├── SKILL.md                           # Agent Skill 主指令（显式触发边界、零干涉原则与双通道流程）
├── README.md                          # 中英文双语项目说明
├── LICENSE                            # MIT 开源协议
├── scripts/
│   ├── answer_tool.py                 # 零依赖 Python 3.10+ 核心 CLI（校验/核验/渲染/归档）
│   └── test_answer_tool.py            # 20 项全覆盖离线单元测试
├── references/
│   └── schema-and-workflow.md         # 完整 JSON 数据契约、CLI 参数速查与视频核验 SOP
└── examples/
    ├── sample-rag-eval.json           # 通过 strict 校验与真实视频核验的端到端示例数据
    └── sample-rag-eval.md             # 脚本确定性渲染出的五板块蒸馏卡片成品
```

---

## English

### Why Answer?

Collaborating with AI Agents in an unfamiliar domain often breaks down for four structural reasons:

1. **Benchmark Drift & False Confidence**: Without knowing what actually separates strong work from mediocre work in a domain, it is easy to optimize misleading proxy metrics.
2. **Always-On Rule Overhead**: Packing heavy teaching rules into global always-on prompts slows down simple daily tasks until users disable them altogether.
3. **Output Without Transferable Skill**: The agent finishes a task, yet the user still lacks a reusable workflow or acceptance checklist for the next project.
4. **Hallucinated Learning URLs**: LLMs frequently fabricate plausible-looking YouTube or Bilibili video IDs that lead to 404 errors or unrelated content.

**Answer** solves these gaps with a hybrid **"LLM Semantic Distillation + Deterministic Code Guardrails"** architecture:

- **Zero-Interference & Explicit Triggering**: Designed for progressive disclosure—completely dormant during regular work and activated only when explicitly invoked. When paired with an execution task, the agent completes the main deliverable first and appends the distilled workflow card at the end.
- **Engineered for Top-15% Human-Agent Collaboration**: Skips textbook fluff and extracts only high-leverage judgment: the real domain edge, transferable pipeline stages, an 80/20 delegation-vs-learning split, and sharp expert audit questions.
- **Code-Enforced Reliability**: A zero-dependency Python 3.10+ CLI (`scripts/answer_tool.py`) strictly validates schema completeness, verifies real video URLs over live endpoints, deterministically renders Markdown, and archives past workflows.

### Five-Section Standardized Output

Every card generated through the deterministic pipeline enforces five fixed sections (see the full rendered example in [examples/sample-rag-eval.md](./examples/sample-rag-eval.md)):

| Section | Contents | Value Delivered |
| --- | --- | --- |
| **1. What** | Domain coordinates, project taxonomy, Top-50% vs. Top-15% edge, anti-cheat redline | Anchors the problem in the right discipline and exposes deceptive metrics early |
| **2. How** | 3–6 transferable workflow stages (each with a concrete **micro-demo**) + 1–3 modern high-leverage shortcuts vs. traditional methods | Distills a reusable SOP for future projects and captures modern tooling leverage |
| **3. Why** | Tool trade-offs & skip risks, 80/20 learning split (80% delegate to Agent / 20% human judgment), >=2 expert audit checks, 1 reusable prompt | Clarifies architectural trade-offs and arms the user with checks that catch agent drift |
| **4. Key Glossary** | Core domain terms + one-sentence plain-language analogy + concrete role in the project | Removes jargon barriers without textbook walls of text |
| **5. Verified Video Resources** | Live-verified direct tutorial links (YouTube oEmbed / Bilibili API / HTTP checks) with watching focus, plus clean search-link fallbacks | Eliminates dead or fabricated links while pointing straight to high-signal tutorials |

### Deterministic Guardrail CLI (`scripts/answer_tool.py`)

Built purely on the Python 3.10+ standard library (zero external packages, Windows UTF-8 safe) with 7 subcommands and 20 offline unit tests:

```bash
# 1. Export a starter JSON contract skeleton
python scripts/answer_tool.py template --output draft.json

# 2. Generate properly encoded fallback search links (Bilibili / YouTube / GitHub)
python scripts/answer_tool.py build-search-links --topic "RAG Evaluation" --keywords "RAGAS,Recall"

# 3. Verify video URLs live (YouTube oEmbed / Bilibili API / HTTP title) and write back status
python scripts/answer_tool.py verify-videos draft.json --write-back

# 4. Run strict schema & anti-hallucination validation (blocks unverified direct_video entries)
python scripts/answer_tool.py validate draft.json --strict

# 5. Deterministically render the five-section Markdown card
python scripts/answer_tool.py render draft.json --strict --output distilled.md

# 6. Archive distilled workflows and list local history
python scripts/answer_tool.py archive draft.json --strict
python scripts/answer_tool.py list
```

### Quick Start

#### Install as an Antigravity / Agent Workspace Skill

Clone directly into your workspace skills folder:

```bash
git clone https://github.com/mtj5576-tech/Answer.git .agents/skills/answer
```

The skill stays silent during normal coding or Q&A. Invoke it explicitly whenever you want a distilled workflow card appended to a task:

- `"Optimize this retrieval pipeline, and append an answer distillation at the end."`
- `"Invoke the answer skill to break down how to approach this domain."`

#### Run Unit Tests

```bash
python -m unittest discover -s scripts -v
```

### Repository Layout

```text
Answer/
├── SKILL.md                           # Agent Skill entrypoint (trigger rules, zero-interference & pipeline)
├── README.md                          # Bilingual documentation (ZH / EN)
├── LICENSE                            # MIT License
├── scripts/
│   ├── answer_tool.py                 # Zero-dependency Python 3.10+ CLI (validate / verify / render / archive)
│   └── test_answer_tool.py            # 20 offline unit tests covering all subcommands & edge cases
├── references/
│   └── schema-and-workflow.md         # Full JSON contract, CLI reference & video verification SOP
└── examples/
    ├── sample-rag-eval.json           # Strict-validated, live-verified end-to-end RAG evaluation example
    └── sample-rag-eval.md             # Deterministically rendered Markdown output
```

### License

Released under the [MIT License](./LICENSE).
