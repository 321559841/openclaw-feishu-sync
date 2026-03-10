"""Create and update the Dashboard overview page in Feishu Wiki."""

from datetime import datetime, timezone

from .config import OpenClawConfig
from .feishu_api import FeishuAPI
from .markdown_to_feishu_blocks import (
    _divider_block,
    _heading_block,
    _text_block,
)
from .state import NodeInfo, SyncState


def _build_dashboard_blocks(
    config: OpenClawConfig,
    state: SyncState,
) -> list[dict]:
    """Build Feishu doc blocks for the Dashboard page."""
    blocks = []

    # Header
    blocks.append(_heading_block(1, "OpenClaw Agent Dashboard"))
    blocks.append(_text_block(
        f"Last synced: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
    ))
    blocks.append(_divider_block())

    # Global config summary
    blocks.append(_heading_block(2, "Global Configuration"))
    blocks.append(_text_block(
        f"**Gateway:** port {config.gateway.port} | "
        f"mode: {config.gateway.mode} | "
        f"bind: {config.gateway.bind} | "
        f"auth: {config.gateway.auth_mode}"
    ))
    blocks.append(_text_block(
        f"**Default model:** {config.default_model}"
    ))
    if config.fallback_models:
        blocks.append(_text_block(
            f"**Fallbacks:** {', '.join(config.fallback_models)}"
        ))
    if config.subagent_model:
        blocks.append(_text_block(
            f"**Subagent model:** {config.subagent_model}"
        ))
    blocks.append(_divider_block())

    # Agent summary
    blocks.append(_heading_block(2, "Agents"))
    for agent in config.agents:
        emoji = agent.identity.emoji or "\U0001f916"
        default_tag = " \u2b50 (default)" if agent.is_default else ""
        model = agent.model or config.default_model
        blocks.append(_text_block(
            f"{emoji} **{agent.name}**{default_tag} \u2014 "
            f"ID: {agent.id} | Model: {model}"
        ))

    blocks.append(_divider_block())

    # Sync status
    blocks.append(_heading_block(2, "Sync Status"))
    blocks.append(_text_block(f"**Wiki Space:** {state.space_id}"))
    blocks.append(_text_block(f"**Agents tracked:** {len(state.agent_nodes)}"))
    blocks.append(_text_block(f"**Files tracked:** {len(state.file_nodes)}"))
    blocks.append(_text_block(f"**Skills tracked:** {len(state.skill_nodes)}"))

    return blocks


def sync_dashboard(
    api: FeishuAPI,
    config: OpenClawConfig,
    state: SyncState,
) -> None:
    """Create or update the Dashboard page."""
    blocks = _build_dashboard_blocks(config, state)

    existing = state.dashboard_node
    existing_token = existing.node_token if existing else None

    node = api.ensure_wiki_node(
        state.space_id,
        "\U0001f4ca Dashboard",
        state.parent_node_token or None,
        existing_node_token=existing_token,
    )

    node_token = node.get("node_token", "")
    document_id = node.get("obj_token", "")

    if not node_token or not document_id:
        print("  \u26a0 Failed to get Dashboard node")
        return

    if existing:
        print("  Updating Dashboard page")
    else:
        print("  Creating Dashboard page")

    api.replace_document_content(document_id, blocks)

    state.dashboard_node = NodeInfo(
        node_token=node_token,
        document_id=document_id,
    )
