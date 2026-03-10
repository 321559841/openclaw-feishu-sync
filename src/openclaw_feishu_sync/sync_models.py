"""Sync Model configurations to Feishu Wiki as a single document."""

from .config import OpenClawConfig
from .feishu_api import FeishuAPI
from .markdown_to_feishu_blocks import (
    _divider_block,
    _heading_block,
    _text_block,
)
from .state import NodeInfo, SyncState


def _determine_roles(
    model_full_id: str,
    config: OpenClawConfig,
) -> list[str]:
    """Determine the roles (primary/fallback/subagent) of a model."""
    roles = []
    if model_full_id == config.default_model:
        roles.append("primary")
    if model_full_id in config.fallback_models:
        roles.append("fallback")
    if model_full_id == config.subagent_model:
        roles.append("subagent")
    for agent in config.agents:
        if agent.model == model_full_id and model_full_id != config.default_model:
            roles.append("primary")
            break
    return list(set(roles)) if roles else ["available"]


def _build_models_blocks(
    config: OpenClawConfig,
    agent_names: dict[str, str],
) -> list[dict]:
    """Build Feishu doc blocks for the Models document."""
    blocks = []
    blocks.append(_heading_block(1, "Models"))
    blocks.append(_divider_block())

    # Collect all known full model IDs from providers
    known_ids: set[str] = set()

    for provider in config.providers:
        for model in provider.models:
            full_id = f"{provider.key}/{model.id}"
            known_ids.add(full_id)
            roles = _determine_roles(full_id, config)

            # Find agents using this model
            using_agents = []
            for agent in config.agents:
                agent_model = agent.model or config.default_model
                if agent_model == full_id:
                    using_agents.append(agent_names.get(agent.id, agent.id))

            blocks.append(_heading_block(2, model.name))
            blocks.append(_text_block(f"**Model ID:** {model.id}"))
            blocks.append(_text_block(f"**Provider:** {provider.key}"))
            if provider.api_type:
                blocks.append(_text_block(f"**API Type:** {provider.api_type}"))
            if provider.base_url:
                blocks.append(_text_block(f"**Base URL:** {provider.base_url}"))
            blocks.append(_text_block(f"**Reasoning:** {model.reasoning}"))
            blocks.append(_text_block(f"**Context Window:** {model.context_window}"))
            blocks.append(_text_block(f"**Max Tokens:** {model.max_tokens}"))
            blocks.append(_text_block(f"**Input Types:** {', '.join(model.input_types)}"))
            blocks.append(_text_block(f"**Role:** {', '.join(roles)}"))
            if using_agents:
                blocks.append(_text_block(f"**Used By:** {', '.join(using_agents)}"))
            blocks.append(_divider_block())

    # Add referenced models not in any provider (e.g. built-in Anthropic models)
    referenced: set[str] = set()
    if config.default_model:
        referenced.add(config.default_model)
    referenced.update(config.fallback_models)
    if config.subagent_model:
        referenced.add(config.subagent_model)
    for agent in config.agents:
        if agent.model:
            referenced.add(agent.model)

    for model_id in sorted(referenced - known_ids):
        roles = _determine_roles(model_id, config)
        provider_key, _, model_name = model_id.partition("/")

        using_agents = []
        for agent in config.agents:
            agent_model = agent.model or config.default_model
            if agent_model == model_id:
                using_agents.append(agent_names.get(agent.id, agent.id))

        blocks.append(_heading_block(2, model_id))
        blocks.append(_text_block(f"**Model ID:** {model_name}"))
        blocks.append(_text_block(f"**Provider:** {provider_key}"))
        blocks.append(_text_block(f"**Role:** {', '.join(roles)}"))
        if using_agents:
            blocks.append(_text_block(f"**Used By:** {', '.join(using_agents)}"))
        blocks.append(_divider_block())

    return blocks


def sync_models(
    api: FeishuAPI,
    config: OpenClawConfig,
    state: SyncState,
) -> None:
    """Sync all model configurations to a single Feishu document."""
    agent_names = {a.id: a.name for a in config.agents}
    blocks = _build_models_blocks(config, agent_names)

    existing = state.models_node
    existing_token = existing.node_token if existing else None

    node = api.ensure_wiki_node(
        state.space_id,
        "\U0001f9e0 Models",
        state.parent_node_token or None,
        existing_node_token=existing_token,
    )

    node_token = node.get("node_token", "")
    document_id = node.get("obj_token", "")

    if not node_token or not document_id:
        print("  \u26a0 Failed to get Models node")
        return

    if existing:
        print("  Updating Models document")
    else:
        print("  Creating Models document")

    api.replace_document_content(document_id, blocks)

    state.models_node = NodeInfo(
        node_token=node_token,
        document_id=document_id,
    )
