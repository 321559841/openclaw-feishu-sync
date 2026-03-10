"""Read and parse OpenClaw configuration."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ModelInfo:
    id: str
    name: str
    reasoning: bool = False
    input_types: list[str] = field(default_factory=lambda: ["text"])
    context_window: int = 200000
    max_tokens: int = 8192


@dataclass
class ProviderInfo:
    key: str
    base_url: str
    api_type: str
    models: list[ModelInfo] = field(default_factory=list)


@dataclass
class AgentIdentity:
    name: str = ""
    emoji: str = ""


@dataclass
class AgentInfo:
    id: str
    name: str
    workspace: str
    agent_dir: str = ""
    model: str = ""
    is_default: bool = False
    identity: AgentIdentity = field(default_factory=AgentIdentity)
    allowed_subagents: list[str] = field(default_factory=list)


@dataclass
class BindingInfo:
    agent_id: str
    channel: str = ""
    account_id: str = ""
    peer: str = ""


@dataclass
class ChannelAccountInfo:
    account_id: str
    channel: str
    bot_token: str = ""
    dm_policy: str = ""
    group_policy: str = ""
    enabled: bool = True


@dataclass
class GatewayInfo:
    port: int = 18789
    mode: str = "local"
    bind: str = "loopback"
    auth_mode: str = "token"


@dataclass
class OpenClawConfig:
    agents: list[AgentInfo] = field(default_factory=list)
    default_model: str = ""
    fallback_models: list[str] = field(default_factory=list)
    subagent_model: str = ""
    providers: list[ProviderInfo] = field(default_factory=list)
    bindings: list[BindingInfo] = field(default_factory=list)
    channel_accounts: list[ChannelAccountInfo] = field(default_factory=list)
    gateway: GatewayInfo = field(default_factory=GatewayInfo)
    raw: dict[str, Any] = field(default_factory=dict)


def parse_config(openclaw_dir: Path) -> OpenClawConfig:
    """Parse ~/.openclaw/openclaw.json into structured data."""
    config_path = openclaw_dir / "openclaw.json"
    if not config_path.exists():
        raise FileNotFoundError(f"Config not found: {config_path}")

    raw = json.loads(config_path.read_text(encoding="utf-8"))
    config = OpenClawConfig(raw=raw)

    # Parse agents
    defaults = raw.get("agents", {}).get("defaults", {})
    default_model_cfg = defaults.get("model", {})
    config.default_model = default_model_cfg.get("primary", "")
    config.fallback_models = default_model_cfg.get("fallbacks", [])
    config.subagent_model = defaults.get("subagents", {}).get("model", "")
    default_workspace = defaults.get("workspace", str(openclaw_dir / "workspace"))

    for agent_raw in raw.get("agents", {}).get("list", []):
        identity_raw = agent_raw.get("identity", {})
        subagents_raw = agent_raw.get("subagents", {})
        agent = AgentInfo(
            id=agent_raw["id"],
            name=agent_raw.get("name", agent_raw["id"]),
            workspace=agent_raw.get("workspace", default_workspace),
            agent_dir=agent_raw.get("agentDir", ""),
            model=agent_raw.get("model", config.default_model),
            is_default=agent_raw.get("default", False),
            identity=AgentIdentity(
                name=identity_raw.get("name", ""),
                emoji=identity_raw.get("emoji", ""),
            ),
            allowed_subagents=subagents_raw.get("allowAgents", []),
        )
        config.agents.append(agent)

    # Parse model providers
    providers_raw = raw.get("models", {}).get("providers", {})
    for provider_key, prov_data in providers_raw.items():
        models = []
        for m in prov_data.get("models", []):
            models.append(ModelInfo(
                id=m["id"],
                name=m.get("name", m["id"]),
                reasoning=m.get("reasoning", False),
                input_types=m.get("input", ["text"]),
                context_window=m.get("contextWindow", 200000),
                max_tokens=m.get("maxTokens", 8192),
            ))
        config.providers.append(ProviderInfo(
            key=provider_key,
            base_url=prov_data.get("baseUrl", ""),
            api_type=prov_data.get("api", ""),
            models=models,
        ))

    # Parse bindings
    for b in raw.get("bindings", []):
        match = b.get("match", {})
        config.bindings.append(BindingInfo(
            agent_id=b["agentId"],
            channel=match.get("channel", ""),
            account_id=match.get("accountId", ""),
            peer=match.get("peer", ""),
        ))

    # Parse channel accounts
    channels_raw = raw.get("channels", {})
    for channel_name, channel_data in channels_raw.items():
        if isinstance(channel_data, dict):
            enabled = channel_data.get("enabled", True)
            for acct_id, acct_data in channel_data.get("accounts", {}).items():
                config.channel_accounts.append(ChannelAccountInfo(
                    account_id=acct_id,
                    channel=channel_name,
                    bot_token=acct_data.get("botToken", ""),
                    dm_policy=acct_data.get("dmPolicy", ""),
                    group_policy=acct_data.get("groupPolicy", ""),
                    enabled=enabled,
                ))

    # Parse gateway
    gw = raw.get("gateway", {})
    config.gateway = GatewayInfo(
        port=gw.get("port", 18789),
        mode=gw.get("mode", "local"),
        bind=gw.get("bind", "loopback"),
        auth_mode=gw.get("auth", {}).get("mode", "token"),
    )

    return config
