"""Pull: Feishu Wiki → Local sync.

Reads data from Feishu Wiki documents and writes back to local
workspace soul files / skills. The wiki structure is identical
to what push (sync) creates.
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .feishu_api import FeishuAPI
from .feishu_blocks_to_markdown import feishu_blocks_to_markdown
from .state import FileNodeInfo, NodeInfo, SyncState, save_state
from .workspace import SOUL_FILE_TYPES


# ── Path rebasing ──

def _rebase_path(remote_path: str, openclaw_dir: Path) -> str:
    """Rebase an absolute path from another machine to the local openclaw_dir."""
    if not remote_path:
        return remote_path
    normalized = remote_path.replace("\\", "/")
    marker = "/.openclaw/"
    idx = normalized.find(marker)
    if idx >= 0:
        relative = normalized[idx + len(marker):]
        return str(openclaw_dir / relative)
    return remote_path


# ── Pull agents ──

def pull_agents(
    api: FeishuAPI,
    state: SyncState,
    openclaw_dir: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Pull all agent nodes from Feishu Wiki.

    Discovers agent nodes under the root parent node by title pattern.
    Returns: {agent_id: {name, node_token, document_id, ...}}
    """
    if not state.space_id:
        print("  ⚠ Wiki space not configured, skipping")
        return {}

    parent = state.parent_node_token or None
    children = api.list_wiki_nodes(state.space_id, parent)
    agents: dict[str, dict[str, Any]] = {}

    for node in children:
        title = node.get("title", "")
        # Agent nodes are titled "🤖 Agent: <name>" or "<emoji> Agent: <name>"
        if "Agent:" not in title:
            continue

        # Extract agent name from title
        agent_name = title.split("Agent:", 1)[-1].strip()
        node_token = node.get("node_token", "")
        document_id = node.get("obj_token", "")

        if not node_token or not document_id:
            continue

        # Read document content to extract agent metadata
        agent_id = agent_name.lower().replace(" ", "-")

        # Try to read the doc body for metadata
        try:
            blocks = api.get_document_blocks(document_id)
            md = feishu_blocks_to_markdown(blocks)

            # Parse metadata from the structured doc
            import re
            aid_match = re.search(r'\*\*Agent ID:\*\*\s*(.+)', md)
            if aid_match:
                agent_id = aid_match.group(1).strip()

            model = ""
            model_match = re.search(r'\*\*Primary Model:\*\*\s*(.+)', md)
            if model_match:
                model = model_match.group(1).strip()

            workspace = ""
            ws_match = re.search(r'\*\*Workspace Path:\*\*\s*(.+)', md)
            if ws_match:
                workspace = ws_match.group(1).strip()
                if openclaw_dir:
                    workspace = _rebase_path(workspace, openclaw_dir)

            is_default = False
            default_match = re.search(r'\*\*Is Default:\*\*\s*(.+)', md)
            if default_match:
                is_default = default_match.group(1).strip().lower() == "true"

        except Exception:
            model = ""
            workspace = ""
            is_default = False

        agents[agent_id] = {
            "name": agent_name,
            "model": model,
            "workspace": workspace,
            "is_default": is_default,
            "node_token": node_token,
            "document_id": document_id,
        }
        state.agent_nodes[agent_id] = NodeInfo(
            node_token=node_token,
            document_id=document_id,
        )

    print(f"  Pulled {len(agents)} agents from Feishu")
    return agents


# ── Pull soul files ──

def pull_soul_files(
    api: FeishuAPI,
    state: SyncState,
    agent_data: dict[str, dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Pull all soul files from Feishu Wiki.

    Each soul file is a wiki node (document) under the agent node.
    Returns: {agent_id: [{file_type, file_name, content}]}
    """
    result: dict[str, list[dict[str, Any]]] = {}

    # Map file type labels back to types
    label_to_type = {
        "Soul": "soul", "Instructions": "instructions", "Tools": "tools",
        "Identity": "identity", "User": "user", "Heartbeat": "heartbeat",
        "Bootstrap": "bootstrap", "Memory": "memory",
    }

    for agent_id, data in agent_data.items():
        agent_node_token = data["node_token"]

        try:
            children = api.list_wiki_nodes(state.space_id, agent_node_token)
        except Exception as e:
            print(f"  ⚠ Failed to list nodes for agent {agent_id}: {e}")
            continue

        for node in children:
            title = node.get("title", "")
            node_token = node.get("node_token", "")
            document_id = node.get("obj_token", "")

            if not node_token or not document_id:
                continue

            # Skip Skills folder
            if "Skills" in title and "🧩" in title:
                continue

            # Determine file type from title
            file_type = None
            for label, ftype in label_to_type.items():
                if label in title:
                    file_type = ftype
                    break

            if not file_type:
                continue

            file_name = SOUL_FILE_TYPES.get(file_type, "")
            if not file_name:
                continue

            try:
                blocks = api.get_document_blocks(document_id)
                content = feishu_blocks_to_markdown(blocks)
            except Exception as e:
                print(f"  ⚠ Failed to read {file_name} for {agent_id}: {e}")
                continue

            if agent_id not in result:
                result[agent_id] = []

            result[agent_id].append({
                "file_type": file_type,
                "file_name": file_name,
                "content": content,
                "node_token": node_token,
                "document_id": document_id,
            })

    total = sum(len(v) for v in result.values())
    print(f"  Pulled {total} soul files from Feishu")
    return result


# ── Pull skills ──

def pull_skills(
    api: FeishuAPI,
    state: SyncState,
    agent_data: dict[str, dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Pull all skills from Feishu Wiki.

    Skills are under a 🧩 Skills folder node for each agent.
    Returns: {agent_id: [{name, content}]}
    """
    result: dict[str, list[dict[str, Any]]] = {}

    for agent_id, data in agent_data.items():
        agent_node_token = data["node_token"]

        try:
            children = api.list_wiki_nodes(state.space_id, agent_node_token)
        except Exception:
            continue

        # Find the Skills folder
        skills_folder_token = None
        for node in children:
            title = node.get("title", "")
            if "Skills" in title and "🧩" in title:
                skills_folder_token = node.get("node_token", "")
                break

        if not skills_folder_token:
            continue

        # List skill nodes under the Skills folder
        try:
            skill_nodes = api.list_wiki_nodes(state.space_id, skills_folder_token)
        except Exception:
            continue

        state.skill_folder_nodes[agent_id] = skills_folder_token

        for skill_node in skill_nodes:
            skill_title = skill_node.get("title", "")
            skill_node_token = skill_node.get("node_token", "")
            skill_doc_id = skill_node.get("obj_token", "")

            if not skill_node_token or not skill_doc_id:
                continue

            # Clean up title (remove emoji prefix)
            skill_name = skill_title.replace("🧩 ", "").replace("🧩", "").strip()

            try:
                blocks = api.get_document_blocks(skill_doc_id)
                content = feishu_blocks_to_markdown(blocks)
            except Exception as e:
                print(f"  ⚠ Failed to read skill {skill_name}: {e}")
                continue

            if agent_id not in result:
                result[agent_id] = []

            result[agent_id].append({
                "name": skill_name,
                "content": content,
            })

            skill_key = f"{agent_id}:{skill_name}"
            state.skill_nodes[skill_key] = NodeInfo(
                node_token=skill_node_token,
                document_id=skill_doc_id,
            )

    total = sum(len(v) for v in result.values())
    print(f"  Pulled {total} skills from Feishu")
    return result


# ── Pull models ──

def _extract_field(md: str, field: str) -> str:
    """Extract a **Field:** value from markdown text."""
    m = re.search(rf'\*\*{re.escape(field)}:\*\*\s*(.+)', md)
    return m.group(1).strip() if m else ""


def pull_models(
    api: FeishuAPI,
    state: SyncState,
) -> list[dict[str, Any]]:
    """Pull model configurations from the Feishu Models document.

    Parses the structured document created by sync_models back into
    a list of model dicts.
    """
    if not state.models_node:
        print("  ⚠ Models node not found in state, skipping")
        return []

    try:
        blocks = api.get_document_blocks(state.models_node.document_id)
        md = feishu_blocks_to_markdown(blocks)
    except Exception as e:
        print(f"  ⚠ Failed to read Models document: {e}")
        return []

    # Split by H2 headings — each model is an H2 section
    sections = re.split(r'^## (.+)$', md, flags=re.MULTILINE)
    # sections = [preamble, title1, body1, title2, body2, ...]

    models: list[dict[str, Any]] = []
    for i in range(1, len(sections) - 1, 2):
        model_name = sections[i].strip()
        body = sections[i + 1]

        model_id = _extract_field(body, "Model ID")
        if not model_id:
            continue

        provider = _extract_field(body, "Provider")
        api_type = _extract_field(body, "API Type")
        base_url = _extract_field(body, "Base URL")
        reasoning_str = _extract_field(body, "Reasoning")
        ctx_str = _extract_field(body, "Context Window")
        max_tok_str = _extract_field(body, "Max Tokens")
        input_types_str = _extract_field(body, "Input Types")
        roles_str = _extract_field(body, "Role")

        models.append({
            "model_name": model_name,
            "model_id": model_id,
            "provider": provider,
            "api_type": api_type,
            "base_url": base_url,
            "reasoning": reasoning_str.lower() == "true",
            "context_window": int(ctx_str) if ctx_str.isdigit() else 200000,
            "max_tokens": int(max_tok_str) if max_tok_str.isdigit() else 8192,
            "input_types": [t.strip() for t in input_types_str.split(",") if t.strip()] or ["text"],
            "roles": [r.strip() for r in roles_str.split(",") if r.strip()],
        })

    print(f"  Pulled {len(models)} models from Feishu")
    return models


# ── Pull bindings ──

def pull_bindings(
    api: FeishuAPI,
    state: SyncState,
) -> list[dict[str, Any]]:
    """Pull binding configurations from the Feishu Bindings document.

    Parses the structured document created by sync_bindings back into
    a list of binding dicts.
    """
    if not state.bindings_node:
        print("  ⚠ Bindings node not found in state, skipping")
        return []

    try:
        blocks = api.get_document_blocks(state.bindings_node.document_id)
        md = feishu_blocks_to_markdown(blocks)
    except Exception as e:
        print(f"  ⚠ Failed to read Bindings document: {e}")
        return []

    # Split by H2 headings — each binding is an H2 section
    sections = re.split(r'^## (.+)$', md, flags=re.MULTILINE)

    bindings: list[dict[str, Any]] = []
    for i in range(1, len(sections) - 1, 2):
        body = sections[i + 1]

        channel = _extract_field(body, "Channel")
        account_id = _extract_field(body, "Account ID")
        agent_id = _extract_field(body, "Agent ID")
        dm_policy = _extract_field(body, "DM Policy")
        group_policy = _extract_field(body, "Group Policy")
        enabled_str = _extract_field(body, "Enabled")

        if not agent_id:
            continue

        bindings.append({
            "channel": channel,
            "account_id": account_id,
            "agent_id": agent_id,
            "dm_policy": dm_policy,
            "group_policy": group_policy,
            "enabled": enabled_str.lower() != "false",
        })

    print(f"  Pulled {len(bindings)} bindings from Feishu")
    return bindings


# ── Write local files ──

def write_soul_files(
    soul_files: dict[str, list[dict[str, Any]]],
    agent_data: dict[str, dict[str, Any]],
) -> int:
    """Write pulled soul files to local workspace directories."""
    count = 0
    for agent_id, files in soul_files.items():
        agent = agent_data.get(agent_id)
        if not agent:
            continue
        workspace = agent.get("workspace", "")
        if not workspace:
            print(f"  ⚠ No workspace path for agent {agent_id}, skipping files")
            continue

        ws_path = Path(workspace)
        ws_path.mkdir(parents=True, exist_ok=True)

        for sf in files:
            file_path = ws_path / sf["file_name"]
            content = sf["content"]
            if not content.strip():
                print(f"  ⏭ {sf['file_name']} is empty, skipping")
                continue

            file_path.write_text(content, encoding="utf-8")
            print(f"  ✓ Wrote {sf['file_name']} → {file_path}")
            count += 1

    return count


def write_skills(
    skills: dict[str, list[dict[str, Any]]],
    agent_data: dict[str, dict[str, Any]],
) -> int:
    """Write pulled skills to local workspace directories."""
    count = 0
    for agent_id, skill_list in skills.items():
        agent = agent_data.get(agent_id)
        if not agent:
            continue
        workspace = agent.get("workspace", "")
        if not workspace:
            continue

        ws_path = Path(workspace)

        for skill in skill_list:
            skill_dir = ws_path / "skills" / skill["name"]
            skill_dir.mkdir(parents=True, exist_ok=True)
            skill_md = skill_dir / "SKILL.md"

            content = skill["content"]
            if not content.strip():
                content = f"---\nname: {skill['name']}\n---\n"

            skill_md.write_text(content, encoding="utf-8")
            print(f"  ✓ Wrote skill {skill['name']} → {skill_md}")
            count += 1

    return count


# ── Write config ──

def write_config(
    openclaw_dir: Path,
    agent_data: dict[str, dict[str, Any]],
    models: list[dict[str, Any]],
    bindings: list[dict[str, Any]],
) -> None:
    """Update openclaw.json with pulled data from Feishu.

    Merges pulled data into existing config, preserving fields
    that Feishu doesn't track (auth, hooks, plugins, etc.).
    """
    config_path = openclaw_dir / "openclaw.json"
    if not config_path.exists():
        print("  ⚠ openclaw.json not found, cannot update config")
        return

    raw = json.loads(config_path.read_text(encoding="utf-8"))

    # ── Update agents list ──
    existing_agents = raw.get("agents", {}).get("list", [])
    existing_by_id = {a["id"]: a for a in existing_agents}

    new_agents_list = []
    for agent_id, data in agent_data.items():
        existing = existing_by_id.get(agent_id, {})

        agent_obj: dict[str, Any] = {
            "id": agent_id,
            "name": data["name"],
            "workspace": data["workspace"],
        }

        # agentDir: use existing, or generate from openclaw_dir
        if existing.get("agentDir"):
            agent_obj["agentDir"] = existing["agentDir"]
        else:
            agent_obj["agentDir"] = str(
                openclaw_dir / "agents" / agent_id / "agent"
            )

        # Model: only set if different from global default
        model = data.get("model", "")
        global_default = (
            raw.get("agents", {})
            .get("defaults", {})
            .get("model", {})
            .get("primary", "")
        )
        if model and model != global_default:
            agent_obj["model"] = model

        if data.get("is_default"):
            agent_obj["default"] = True

        # Preserve identity and subagents from existing config
        if existing.get("identity"):
            agent_obj["identity"] = existing["identity"]
        if existing.get("subagents"):
            agent_obj["subagents"] = existing["subagents"]

        new_agents_list.append(agent_obj)

    if new_agents_list:
        if "agents" not in raw:
            raw["agents"] = {}
        raw["agents"]["list"] = new_agents_list

        # Create workspace and agentDir directories
        for agent_obj in new_agents_list:
            ws = Path(agent_obj["workspace"])
            ws.mkdir(parents=True, exist_ok=True)
            if agent_obj.get("agentDir"):
                Path(agent_obj["agentDir"]).mkdir(parents=True, exist_ok=True)

    # ── Update models (only structural fields, preserve sensitive data) ──
    if models:
        # Group models by provider
        provider_models: dict[str, list[dict]] = {}
        provider_info: dict[str, dict] = {}
        for m in models:
            provider_key = m["provider"]
            if provider_key not in provider_models:
                provider_models[provider_key] = []
                provider_info[provider_key] = {
                    "base_url": m.get("base_url", ""),
                    "api_type": m.get("api_type", ""),
                }
            provider_models[provider_key].append(m)

        existing_providers = raw.get("models", {}).get("providers", {})

        for pkey, model_list in provider_models.items():
            existing_prov = existing_providers.get(pkey, {})

            prov_data: dict[str, Any] = {
                "models": [],
            }
            if provider_info[pkey]["base_url"]:
                prov_data["baseUrl"] = provider_info[pkey]["base_url"]
            if provider_info[pkey]["api_type"]:
                prov_data["api"] = provider_info[pkey]["api_type"]

            # Preserve sensitive fields from existing
            for preserve_key in ("apiKey", "apiSecret", "orgId"):
                if preserve_key in existing_prov:
                    prov_data[preserve_key] = existing_prov[preserve_key]

            for m in model_list:
                model_obj: dict[str, Any] = {
                    "id": m["model_id"],
                    "name": m["model_name"],
                    "reasoning": m.get("reasoning", False),
                    "input": m.get("input_types", ["text"]),
                    "contextWindow": m.get("context_window", 200000),
                    "maxTokens": m.get("max_tokens", 8192),
                }

                # Preserve cost from existing
                existing_models = existing_prov.get("models", [])
                for em in existing_models:
                    if em.get("id") == m["model_id"]:
                        if "cost" in em:
                            model_obj["cost"] = em["cost"]
                        break

                prov_data["models"].append(model_obj)

            if "models" not in raw:
                raw["models"] = {}
            if "providers" not in raw["models"]:
                raw["models"]["providers"] = {}
            raw["models"]["providers"][pkey] = prov_data

        # Update default/fallback/subagent model roles
        for m in models:
            full_id = f"{m['provider']}/{m['model_id']}"
            roles = m.get("roles", [])
            if "primary" in roles:
                raw.setdefault("agents", {}).setdefault(
                    "defaults", {}
                ).setdefault("model", {})["primary"] = full_id
            if "fallback" in roles:
                fallbacks = (
                    raw.setdefault("agents", {})
                    .setdefault("defaults", {})
                    .setdefault("model", {})
                    .get("fallbacks", [])
                )
                if full_id not in fallbacks:
                    fallbacks.append(full_id)
                raw["agents"]["defaults"]["model"]["fallbacks"] = fallbacks
            if "subagent" in roles:
                raw.setdefault("agents", {}).setdefault(
                    "defaults", {}
                ).setdefault("subagents", {})["model"] = full_id

    # ── Update bindings ──
    if bindings:
        new_bindings = []
        for b in bindings:
            if not b.get("agent_id"):
                continue
            binding_obj: dict[str, Any] = {
                "agentId": b["agent_id"],
                "match": {},
            }
            if b.get("channel"):
                binding_obj["match"]["channel"] = b["channel"]
            if b.get("account_id"):
                binding_obj["match"]["accountId"] = b["account_id"]
            new_bindings.append(binding_obj)

        raw["bindings"] = new_bindings

        # Update channel account policies (NOT bot tokens - sensitive)
        channels_raw = raw.get("channels", {})
        for b in bindings:
            channel = b.get("channel", "")
            account_id = b.get("account_id", "")
            if not channel or not account_id:
                continue
            if channel in channels_raw and isinstance(channels_raw[channel], dict):
                accounts = channels_raw[channel].get("accounts", {})
                if account_id in accounts:
                    if b.get("dm_policy"):
                        accounts[account_id]["dmPolicy"] = b["dm_policy"]
                    if b.get("group_policy"):
                        accounts[account_id]["groupPolicy"] = b["group_policy"]
                channels_raw[channel]["enabled"] = b.get("enabled", True)

    # ── Write config ──
    # Backup first
    backup_path = config_path.with_suffix(".json.bak")
    backup_path.write_text(
        config_path.read_text(encoding="utf-8"), encoding="utf-8"
    )
    print(f"  ✓ Backed up config to {backup_path}")

    raw.setdefault("meta", {})["lastTouchedAt"] = (
        datetime.now(timezone.utc).isoformat()
    )

    config_path.write_text(
        json.dumps(raw, indent=4, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"  ✓ Updated {config_path}")


# ── Main pull function ──

def pull_all(
    api: FeishuAPI,
    state: SyncState,
    openclaw_dir: Path,
    only: str | None = None,
    skip: set[str] | None = None,
) -> None:
    """Pull all data from Feishu Wiki to local files.

    Args:
        api: FeishuAPI instance.
        state: Current sync state.
        openclaw_dir: Path to ~/.openclaw
        only: Optional filter (agents|soul|...|skills|models|bindings)
        skip: Optional set of types to skip (e.g. {"models", "bindings"})
    """
    skip = skip or set()

    pull_targets = set()
    if only:
        pull_targets.add(only)
    else:
        pull_targets = {
            "agents", "soul", "instructions", "tools", "identity",
            "user", "heartbeat", "bootstrap", "memory",
            "skills", "models", "bindings",
        }
    pull_targets -= skip

    # 1. Pull agents first
    agent_data = pull_agents(api, state, openclaw_dir)
    if not agent_data:
        print("  ⚠ No agents found in Feishu, aborting pull")
        return

    # Determine sync-enabled agents
    sync_enabled_ids: set[str] = set()
    for agent_id in agent_data:
        if state.sync_enabled.get(agent_id, True):
            sync_enabled_ids.add(agent_id)
    if not sync_enabled_ids:
        sync_enabled_ids = set(agent_data.keys())

    # 2. Pull soul files
    soul_types = {"soul", "instructions", "tools", "identity", "user", "heartbeat", "bootstrap", "memory"}
    soul_files: dict[str, list[dict[str, Any]]] = {}
    if pull_targets & soul_types:
        soul_files = pull_soul_files(api, state, agent_data)
        if only and only in soul_types:
            for agent_id in list(soul_files.keys()):
                soul_files[agent_id] = [
                    sf for sf in soul_files[agent_id]
                    if sf["file_type"] == only
                ]

    # 3. Pull skills
    skills: dict[str, list[dict[str, Any]]] = {}
    if "skills" in pull_targets:
        skills = pull_skills(api, state, agent_data)

    # 4. Pull models
    models: list[dict[str, Any]] = []
    if "models" in pull_targets:
        models = pull_models(api, state)

    # 5. Pull bindings
    bindings: list[dict[str, Any]] = []
    if "bindings" in pull_targets:
        bindings = pull_bindings(api, state)

    # Filter by sync-enabled agents
    soul_files = {k: v for k, v in soul_files.items() if k in sync_enabled_ids}
    skills = {k: v for k, v in skills.items() if k in sync_enabled_ids}
    bindings = [b for b in bindings if b.get("agent_id") in sync_enabled_ids]
    agent_data_for_write = {
        k: v for k, v in agent_data.items() if k in sync_enabled_ids
    }

    # ── Write to local ──
    print("\nWriting to local files...")

    if soul_files:
        n = write_soul_files(soul_files, agent_data)
        print(f"  Wrote {n} soul files")

    if skills:
        n = write_skills(skills, agent_data)
        print(f"  Wrote {n} skills")

    # Write config (agents, models, bindings)
    if pull_targets & {"agents", "models", "bindings"}:
        write_config(openclaw_dir, agent_data_for_write, models, bindings)

    save_state(state)
