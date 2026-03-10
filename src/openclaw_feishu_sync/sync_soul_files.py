"""Sync soul files (Soul, Instructions, Tools, Identity, User, Heartbeat, Bootstrap, Memory) to Feishu Wiki.

Each soul file becomes a wiki node (document) under the agent's node.
"""

from .config import AgentInfo
from .feishu_api import FeishuAPI
from .markdown_to_feishu_blocks import markdown_to_feishu_blocks
from .state import FileNodeInfo, NodeInfo, SyncState, is_file_changed
from .workspace import SoulFile, WorkspaceData

# Map soul file type → display name for node title
FILE_TYPE_LABELS = {
    "soul": "Soul",
    "instructions": "Instructions",
    "tools": "Tools",
    "identity": "Identity",
    "user": "User",
    "heartbeat": "Heartbeat",
    "bootstrap": "Bootstrap",
    "memory": "Memory",
}

# Map soul file type → emoji for node title
FILE_TYPE_EMOJI = {
    "soul": "\U0001f47b",
    "instructions": "\U0001f4cb",
    "tools": "\U0001f527",
    "identity": "\U0001faaa",
    "user": "\U0001f464",
    "heartbeat": "\U0001f493",
    "bootstrap": "\U0001f680",
    "memory": "\U0001f9e0",
}


def _soul_file_title(agent_name: str, file_type: str) -> str:
    """Generate wiki node title for a soul file."""
    emoji = FILE_TYPE_EMOJI.get(file_type, "\U0001f4c4")
    label = FILE_TYPE_LABELS.get(file_type, file_type)
    return f"{emoji} {agent_name} \u2014 {label}"


def sync_soul_files(
    api: FeishuAPI,
    agent: AgentInfo,
    workspace_data: WorkspaceData,
    state: SyncState,
    agent_node: NodeInfo,
    force: bool = False,
) -> None:
    """Sync all soul files for a single agent.

    Each soul file is synced independently — if one fails, it is skipped.
    """
    for soul_file in workspace_data.soul_files:
        # Check if file has changed
        if not force and not is_file_changed(state, soul_file.file_path, soul_file.mtime):
            print(f"  \u23ed {soul_file.file_name} unchanged, skipping")
            continue

        try:
            title = _soul_file_title(agent.name, soul_file.file_type)
            blocks = markdown_to_feishu_blocks(soul_file.content)

            existing = state.file_nodes.get(soul_file.file_path)
            existing_token = existing.node_token if existing else None

            node = api.ensure_wiki_node(
                state.space_id,
                title,
                agent_node.node_token,
                existing_node_token=existing_token,
            )

            node_token = node.get("node_token", "")
            document_id = node.get("obj_token", "")

            if not node_token or not document_id:
                print(f"  \u26a0 Failed to get node for {soul_file.file_name}")
                continue

            if existing:
                print(f"  Updating {soul_file.file_name}")
            else:
                print(f"  Creating {soul_file.file_name}")

            api.replace_document_content(document_id, blocks)

            state.file_nodes[soul_file.file_path] = FileNodeInfo(
                mtime=soul_file.mtime,
                node_token=node_token,
                document_id=document_id,
            )

        except Exception as e:
            print(f"  \u274c Failed to sync {soul_file.file_name}: {e}")
            print(f"     Skipping and continuing...")
