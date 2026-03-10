"""Pull: Feishu Wiki → Local sync.

Reads data from Feishu Wiki documents and writes back to local
workspace soul files / skills. The wiki structure is identical
to what push (sync) creates.
"""

import json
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
        only: Optional filter (agents|soul|...|skills)
        skip: Optional set of types to skip
    """
    skip = skip or set()

    pull_targets = set()
    if only:
        pull_targets.add(only)
    else:
        pull_targets = {
            "agents", "soul", "instructions", "tools", "identity",
            "user", "heartbeat", "bootstrap", "memory", "skills",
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

    # Filter by sync-enabled agents
    soul_files = {k: v for k, v in soul_files.items() if k in sync_enabled_ids}
    skills = {k: v for k, v in skills.items() if k in sync_enabled_ids}

    # ── Write to local ──
    print("\nWriting to local files...")

    if soul_files:
        n = write_soul_files(soul_files, agent_data)
        print(f"  Wrote {n} soul files")

    if skills:
        n = write_skills(skills, agent_data)
        print(f"  Wrote {n} skills")

    save_state(state)
