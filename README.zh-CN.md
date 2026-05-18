# tacit-kb（隐性知识库）

> 将 AI 对话转化为复利知识图谱。tacit-kb 是一个面向 Claude Code 的知识编译引擎——摄取文档、提炼模式、沉淀决策，构建随时间指数增长的个人知识库。

[![CI](https://github.com/mr-shaper/tacit-kb/actions/workflows/ci.yml/badge.svg)](https://github.com/mr-shaper/tacit-kb/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Release](https://img.shields.io/github/v/release/mr-shaper/tacit-kb?include_prereleases)](https://github.com/mr-shaper/tacit-kb/releases)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-2.x+-blueviolet)](https://github.com/anthropics/claude-code)

[English](README.md) | 中文

---

## 什么是 tacit-kb？

tacit-kb 实现了 **Compound Engineering（复利工程）** 原则：每一条捕获的知识都被结构化、连接并可检索——随着时间推移产生指数级回报。

**三层架构：**
1. **路由层**（`doc-sync` skill）——基于指纹的摄取流水线，含变更路由
2. **后端层**（`tacit-kb` plugin）——知识编译：原子化 → 嵌入 → 索引 → 查询
3. **Hook 层**（`compound-selfcheck-plugin`）——每次大型写入后自动提醒摄取

---

## 快速开始

### 前置要求

| 依赖 | 版本 | 安装 |
|------|------|------|
| Claude Code CLI | ≥ 1.0 | `npm install -g @anthropic-ai/claude-code` |
| Python 运行时 | ≥ 3.11（venv 在 `~/.venvs/tacit-kb/`） | `brew install python@3.11` |
| Obsidian + obsidian-cli | 任意 | `npm install -g obsidian-cli` |
| jq | ≥ 1.6 | `brew install jq` |
| 可选：智谱 BigModel API key | — | `ZAI_API_KEY` 环境变量 |

### 一键安装

```bash
git clone https://github.com/<your-github-username>/tacit-kb.git
cd tacit-kb
bash bootstrap.sh
```

包含 10 个步骤：环境检查 → Claude Code → Obsidian → Obsidian CLI → Python venv → 依赖安装 → 文件安装 → ZAI_API_KEY → doctor → 欢迎指引。

### 验证安装

```bash
bash doctor.sh
```

期望输出：5/5 PASS（如未设置 `ZAI_API_KEY` 则为 4 PASS + 1 WARN）。

---

## 使用方法

### 摄取文档

```bash
bash ~/.claude/scripts/kb-ingest-compile.sh /path/to/doc.md ai-systems
# 执行：指纹 → 路由 → 摄取 → 编译 → 验证
```

### 查询知识库

```bash
python3 ~/.claude/plugins/tacit-kb/scripts/kb.py query "hybrid search embedding" --domain ai-systems --top 5
```

### 提炼决策模式

```bash
python3 ~/.claude/plugins/tacit-kb/scripts/kb.py extract --type decision --write
# 从最近对话提炼隐性知识 → 写入 patterns/decisions/
```

### 检查 KB 状态

```bash
python3 ~/.claude/plugins/tacit-kb/scripts/kb.py status
```

---

## 文档

| 文档 | 说明 |
|------|------|
| [docs/OVERVIEW.md](docs/OVERVIEW.md) | tacit-kb 是什么？一页纸介绍 |
| [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) | 三层架构详解 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Plugin + Skill 拓扑图 |
| [docs/ONBOARDING.md](docs/ONBOARDING.md) | 首次安装指南 |
| [docs/DOCTOR.md](docs/DOCTOR.md) | doctor.sh 检测项说明 |
| [docs/COMPOUND-ENGINEERING.md](docs/COMPOUND-ENGINEERING.md) | tacit-kb 背后的哲学 |
| [docs/LAWS.md](docs/LAWS.md) | 防御性编程铁律 |
| [docs/SKILLS.md](docs/SKILLS.md) | Skill 发现与路由指南 |

---

## 贡献

参见 [CONTRIBUTING.md](CONTRIBUTING.md)。提交 PR 前请运行 `bash doctor.sh`。

## 许可证

MIT — 参见 [LICENSE](LICENSE)。
