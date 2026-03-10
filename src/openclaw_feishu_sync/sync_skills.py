"""Sync Skills to Feishu Wiki.

Each agent gets a Skills folder node, with individual skill docs inside.
"""

from .config import AgentInfo
from .feishu_api import FeishuAPI
from .markdown_to_feishu_blocks import markdown_to_feishu_blocks
from .state import NodeInfo, SyncState
from .workspace import WorkspaceData


def sync_skills(
    api: FeishuAPI,
    agent: AgentInfo,
    workspace_data: WorkspaceData,
    state: SyncState,
    agent_node: NodeInfo,
) -> None:
    """Sync all skills for a single agent."""
    if not workspace_data.skills:
        return

    # Ensure Skills folder node exists under agent
    skills_folder_token = state.skill_folder_nodes.get(agent.id)
    folder_node = api.ensure_wiki_node(
        state.space_id,
        f"\U0001f9e9 Skills",
        agent_node.node_token,
        existing_node_token=skills_folder_token,
    )
    folder_token = folder_node.get("node_token", "")
    if not folder_token:
        print("  \u26a0 Failed to create Skills folder, skipping")
        return
    state.skill_folder_nodes[agent.id] = folder_token

    for skill in workspace_data.skills:
        try:
            skill_key = f"{agent.id}:{skill.name}"
            title = f"\U0001f9e9 {skill.name}"
            blocks = markdown_to_feishu_blocks(skill.content)

            existing = state.skill_nodes.get(skill_key)
            existing_token = existing.node_token if existing else None

            node = api.ensure_wiki_node(
                state.space_id,
                title,
                folder_token,
                existing_node_token=existing_token,
            )

            node_token = node.get("node_token", "")
            document_id = node.get("obj_token", "")

            if not node_token or not document_id:
                print(f"  \u26a0 Failed to get node for skill {skill.name}")
                continue

            if existing:
                print(f"  Updating skill: {skill.name}")
            else:
                print(f"  Creating skill: {skill.name}")

            api.replace_document_content(document_id, blocks)

            state.skill_nodes[skill_key] = NodeInfo(
                node_token=node_token,
                document_id=document_id,
            )

        except Exception as e:
            print(f"  \u274c Failed to sync skill {skill.name}: {e}")
            print(f"     Skipping and continuing...")
