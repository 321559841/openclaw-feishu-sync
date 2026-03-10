"""Sync Channel Bindings to Feishu Wiki as a single document."""

from .config import OpenClawConfig
from .feishu_api import FeishuAPI
from .markdown_to_feishu_blocks import (
    _divider_block,
    _heading_block,
    _text_block,
)
from .sanitize import sanitize_bot_token
from .state import NodeInfo, SyncState


def _find_channel_account(config: OpenClawConfig, channel: str, account_id: str):
    """Find channel account config for a binding."""
    for ca in config.channel_accounts:
        if ca.channel == channel and ca.account_id == account_id:
            return ca
    return None


def _build_bindings_blocks(
    config: OpenClawConfig,
    sync_enabled_ids: set[str] | None = None,
) -> list[dict]:
    """Build Feishu doc blocks for the Bindings document."""
    blocks = []
    blocks.append(_heading_block(1, "Bindings"))
    blocks.append(_divider_block())

    for binding in config.bindings:
        if sync_enabled_ids is not None and binding.agent_id not in sync_enabled_ids:
            continue

        label = f"{binding.channel}:{binding.account_id} \u2192 {binding.agent_id}"
        ca = _find_channel_account(config, binding.channel, binding.account_id)
        dm_policy = ca.dm_policy if ca else ""
        group_policy = ca.group_policy if ca else ""
        enabled = ca.enabled if ca else True
        bot_token_masked = sanitize_bot_token(ca.bot_token) if ca else ""

        blocks.append(_heading_block(2, label))
        blocks.append(_text_block(f"**Channel:** {binding.channel}"))
        blocks.append(_text_block(f"**Account ID:** {binding.account_id}"))
        blocks.append(_text_block(f"**Agent ID:** {binding.agent_id}"))
        if dm_policy:
            blocks.append(_text_block(f"**DM Policy:** {dm_policy}"))
        if group_policy:
            blocks.append(_text_block(f"**Group Policy:** {group_policy}"))
        blocks.append(_text_block(f"**Enabled:** {enabled}"))
        if bot_token_masked:
            blocks.append(_text_block(f"**Bot Token:** {bot_token_masked}"))
        blocks.append(_divider_block())

    return blocks


def sync_bindings(
    api: FeishuAPI,
    config: OpenClawConfig,
    state: SyncState,
    sync_enabled_ids: set[str] | None = None,
) -> None:
    """Sync channel bindings to a single Feishu document."""
    blocks = _build_bindings_blocks(config, sync_enabled_ids)

    existing = state.bindings_node
    existing_token = existing.node_token if existing else None

    node = api.ensure_wiki_node(
        state.space_id,
        "\U0001f517 Bindings",
        state.parent_node_token or None,
        existing_node_token=existing_token,
    )

    node_token = node.get("node_token", "")
    document_id = node.get("obj_token", "")

    if not node_token or not document_id:
        print("  \u26a0 Failed to get Bindings node")
        return

    if existing:
        print("  Updating Bindings document")
    else:
        print("  Creating Bindings document")

    api.replace_document_content(document_id, blocks)

    state.bindings_node = NodeInfo(
        node_token=node_token,
        document_id=document_id,
    )
