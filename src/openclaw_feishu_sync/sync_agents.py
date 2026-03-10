"""Sync Agent records to Feishu Wiki as document nodes.

Each agent becomes a wiki node (Feishu Doc) under the root node.
The document body contains agent metadata as structured text.
"""

from datetime import datetime, timezone

from .config import AgentInfo, OpenClawConfig
from .feishu_api import FeishuAPI
from .markdown_to_feishu_blocks import (
    _callout_block,
    _divider_block,
    _heading_block,
    _text_block,
)
from .state import NodeInfo, SyncState


def _agent_title(agent: AgentInfo) -> str:
    """Generate wiki node title for an agent."""
    emoji = agent.identity.emoji or "\U0001f916"
    return f"{emoji} Agent: {agent.name}"


def _agent_doc_blocks(agent: AgentInfo, config: OpenClawConfig) -> list[dict]:
    """Build Feishu doc blocks for an agent page."""
    model = agent.model or config.default_model
    blocks = []

    blocks.append(_heading_block(1, f"Agent: {agent.name}"))
    blocks.append(_divider_block())

    # Metadata section
    blocks.append(_heading_block(2, "Metadata"))
    blocks.append(_text_block(f"**Agent ID:** {agent.id}"))
    blocks.append(_text_block(f"**Primary Model:** {model}"))
    blocks.append(_text_block(f"**Workspace Path:** {agent.workspace}"))
    blocks.append(_text_block(f"**Is Default:** {agent.is_default}"))

    if agent.identity.name or agent.identity.emoji:
        blocks.append(_heading_block(2, "Identity"))
        blocks.append(_text_block(f"**Name:** {agent.identity.name}"))
        blocks.append(_text_block(f"**Emoji:** {agent.identity.emoji}"))

    if agent.allowed_subagents:
        blocks.append(_heading_block(2, "Subagents"))
        blocks.append(_text_block(f"**Allowed:** {', '.join(agent.allowed_subagents)}"))

    blocks.append(_divider_block())
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    blocks.append(_text_block(f"*Last synced: {now}*"))

    return blocks


def sync_agents(
    api: FeishuAPI,
    config: OpenClawConfig,
    state: SyncState,
) -> tuple[dict[str, NodeInfo], set[str]]:
    """Sync all agents to Feishu Wiki.

    Each agent gets a wiki node (document) under the root node.
    The document body contains agent metadata.

    Returns:
        (agent_nodes, sync_enabled_ids)
        agent_nodes: {agent_id: NodeInfo}
        sync_enabled_ids: set of agent_ids where sync is enabled
    """
    agent_nodes: dict[str, NodeInfo] = {}
    sync_enabled_ids: set[str] = set()

    for agent in config.agents:
        title = _agent_title(agent)
        blocks = _agent_doc_blocks(agent, config)

        existing = state.agent_nodes.get(agent.id)
        existing_token = existing.node_token if existing else None

        try:
            node = api.ensure_wiki_node(
                state.space_id,
                title,
                state.parent_node_token or None,
                existing_node_token=existing_token,
            )

            node_token = node.get("node_token", "")
            document_id = node.get("obj_token", "")

            if not node_token or not document_id:
                print(f"  \u26a0 Failed to get node info for agent {agent.name}")
                continue

            node_info = NodeInfo(node_token=node_token, document_id=document_id)
            agent_nodes[agent.id] = node_info

            # Update document content
            if existing:
                print(f"  Updating agent: {agent.name}")
            else:
                print(f"  Creating agent: {agent.name}")
            api.replace_document_content(document_id, blocks)

            # Check sync enabled status from state (default: True for new agents)
            if agent.id in state.sync_enabled:
                if state.sync_enabled[agent.id]:
                    sync_enabled_ids.add(agent.id)
            else:
                # New agent — default sync enabled
                state.sync_enabled[agent.id] = True
                sync_enabled_ids.add(agent.id)

        except Exception as e:
            print(f"  \u274c Failed to sync agent {agent.name}: {e}")
            # Preserve existing state if available
            if existing:
                agent_nodes[agent.id] = existing
                if state.sync_enabled.get(agent.id, True):
                    sync_enabled_ids.add(agent.id)

    state.agent_nodes = agent_nodes
    return agent_nodes, sync_enabled_ids
