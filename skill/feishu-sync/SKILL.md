---
name: feishu-sync
description: Sync OpenClaw agent configuration and soul files to Feishu Wiki (飞书知识库). Push, pull, clone, and manage agent backups in Feishu.
---

# Feishu Sync Skill

Sync your OpenClaw agent setup to a Feishu Wiki space.

## Commands

```bash
# Initialize (first time)
openclaw-feishu init --space-id <wiki-space-id>

# Push local → Feishu
openclaw-feishu sync
openclaw-feishu push --only soul --force

# Pull Feishu → local
openclaw-feishu pull
openclaw-feishu pull --only tools

# Clone to new device
openclaw-feishu clone --space-id <id>

# Check status
openclaw-feishu status

# Repair structure
openclaw-feishu migrate
```

## Setup

1. Create a Feishu app at https://open.feishu.cn/
2. Enable permissions: `wiki:wiki`, `docx:document`
3. Create a Wiki space and add the app as member
4. Set `FEISHU_APP_ID` and `FEISHU_APP_SECRET` in `.env`

## Sync Types

Use `--only <type>` to sync individual components:
- `soul`, `instructions`, `tools`, `identity`, `user`, `heartbeat`, `bootstrap`, `memory`
- `skills`, `models`, `bindings`, `dashboard`
