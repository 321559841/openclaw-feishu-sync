# openclaw-feishu-sync

Sync your [OpenClaw](https://github.com/openclaw/openclaw) agent configuration and soul files to [Feishu Wiki](https://www.feishu.cn/) (飞书知识库).

[English](#english) | [中文](#中文)

---

## English

### What it does

`openclaw-feishu-sync` pushes your OpenClaw agent setup to a Feishu Wiki space as structured documents, giving you:

- **Browsable backup** — view all your agents, soul files, skills, models, and bindings in Feishu
- **Cross-device sync** — clone config from Feishu to a new machine
- **Two-way sync** — pull changes from Feishu back to local files
- **Auto-redaction** — bot tokens and API keys are masked before syncing

### Wiki Structure

```
📚 OpenClaw Backup (Wiki Space)
  ├── 🤖 Agent: main
  │     ├── 👻 main — Soul
  │     ├── 📋 main — Instructions
  │     ├── 🔧 main — Tools
  │     ├── 🪪 main — Identity
  │     ├── 👤 main — User
  │     ├── 💓 main — Heartbeat
  │     ├── 🧠 main — Memory
  │     └── 🧩 Skills
  │           ├── 🧩 weather
  │           └── 🧩 github
  ├── 🧠 Models
  ├── 🔗 Bindings
  └── 📊 Dashboard
```

### Quick Start

1. **Create a Feishu App** at [Feishu Open Platform](https://open.feishu.cn/)
   - Enable permissions: `wiki:wiki`, `docx:document`
   - Get your App ID and App Secret

2. **Create a Wiki space** in Feishu and add the app as a member

3. **Install**
   ```bash
   pip install -e .
   ```

4. **Configure**
   ```bash
   cp .env.example .env
   # Edit .env with your FEISHU_APP_ID and FEISHU_APP_SECRET
   ```

5. **Initialize**
   ```bash
   openclaw-feishu init --space-id <your-wiki-space-id>
   ```

6. **Sync**
   ```bash
   openclaw-feishu sync          # Push all
   openclaw-feishu sync --only soul  # Push only SOUL.md
   openclaw-feishu sync --force      # Force full re-sync
   ```

### Commands

| Command | Description |
|---------|-------------|
| `init` | Create wiki structure in a Feishu Wiki space |
| `sync` / `push` | Push local data → Feishu Wiki |
| `pull` | Pull Feishu Wiki → local files |
| `clone` | Clone config from Feishu to a new device |
| `status` | Show current sync status |
| `migrate` | Verify and repair wiki structure |

### Options

```bash
openclaw-feishu init --space-id <id> [--parent-node <token>]
openclaw-feishu sync [--only <type>] [--force]
openclaw-feishu pull [--only <type>] [--skip-models] [--skip-bindings]
openclaw-feishu clone --space-id <id> [--parent-node <token>] [--skip-models] [--skip-bindings]
```

### Environment Variables

| Variable | Description |
|----------|-------------|
| `FEISHU_APP_ID` | Feishu app ID |
| `FEISHU_APP_SECRET` | Feishu app secret |
| `OPENCLAW_DIR` | OpenClaw config directory (default: `~/.openclaw`) |

### State

Sync state is stored in `~/.openclaw-feishu-sync/state.json`. This tracks wiki node tokens and file modification times for incremental sync.

---

## 中文

### 功能介绍

`openclaw-feishu-sync` 将 OpenClaw AI agent 配置同步到飞书知识库，提供：

- **可浏览的备份** — 在飞书中查看所有 agent、灵魂文件、技能、模型和绑定
- **跨设备同步** — 从飞书克隆配置到新设备
- **双向同步** — 从飞书拉取修改回本地文件
- **自动脱敏** — Bot Token 和 API Key 在同步前自动打码

### 快速开始

1. **创建飞书应用** — 前往[飞书开放平台](https://open.feishu.cn/)
   - 启用权限：`wiki:wiki`、`docx:document`
   - 获取 App ID 和 App Secret

2. **创建知识库** — 在飞书中创建知识库并添加应用为成员

3. **安装**
   ```bash
   pip install -e .
   ```

4. **配置**
   ```bash
   cp .env.example .env
   # 编辑 .env 填入 FEISHU_APP_ID 和 FEISHU_APP_SECRET
   ```

5. **初始化**
   ```bash
   openclaw-feishu init --space-id <知识库空间ID>
   ```

6. **同步**
   ```bash
   openclaw-feishu sync              # 推送全部
   openclaw-feishu sync --only soul  # 仅推送 SOUL.md
   openclaw-feishu pull              # 从飞书拉取到本地（含模型和绑定配置）
   openclaw-feishu pull --only models  # 仅拉取模型配置
   ```

### 需要的飞书应用权限

- `wiki:wiki` — 知识库读写
- `docx:document` — 文档读写

### 许可证

MIT

---

## Related

- [openclaw-notion-sync](https://github.com/321559841/openclaw-notion-sync) — Sync to Notion
- [OpenClaw](https://github.com/openclaw/openclaw) — AI Agent Platform
