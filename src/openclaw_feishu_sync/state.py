"""Local sync state management for Feishu Wiki."""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


STATE_DIR = Path.home() / ".openclaw-feishu-sync"
STATE_FILE = STATE_DIR / "state.json"


@dataclass
class NodeInfo:
    node_token: str
    document_id: str


@dataclass
class FileNodeInfo:
    mtime: float
    node_token: str
    document_id: str


@dataclass
class SyncState:
    last_sync: str = ""
    config_hash: str = ""
    space_id: str = ""
    parent_node_token: str = ""
    # agent_id → NodeInfo
    agent_nodes: dict[str, NodeInfo] = field(default_factory=dict)
    # file_path → FileNodeInfo
    file_nodes: dict[str, FileNodeInfo] = field(default_factory=dict)
    # "agent_id:skill_name" → NodeInfo
    skill_nodes: dict[str, NodeInfo] = field(default_factory=dict)
    # agent_id → node_token of Skills folder
    skill_folder_nodes: dict[str, str] = field(default_factory=dict)
    # Global nodes
    models_node: NodeInfo | None = None
    bindings_node: NodeInfo | None = None
    dashboard_node: NodeInfo | None = None
    # Sync Enabled flags per agent (from agent doc metadata)
    sync_enabled: dict[str, bool] = field(default_factory=dict)


def load_state() -> SyncState:
    """Load sync state from disk."""
    if not STATE_FILE.exists():
        return SyncState()

    data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    state = SyncState(
        last_sync=data.get("last_sync", ""),
        config_hash=data.get("config_hash", ""),
        space_id=data.get("space_id", ""),
        parent_node_token=data.get("parent_node_token", ""),
        sync_enabled=data.get("sync_enabled", {}),
    )

    for agent_id, ndata in data.get("agent_nodes", {}).items():
        state.agent_nodes[agent_id] = NodeInfo(
            node_token=ndata["node_token"],
            document_id=ndata["document_id"],
        )

    for path, fdata in data.get("file_nodes", {}).items():
        state.file_nodes[path] = FileNodeInfo(
            mtime=fdata["mtime"],
            node_token=fdata["node_token"],
            document_id=fdata["document_id"],
        )

    for key, ndata in data.get("skill_nodes", {}).items():
        state.skill_nodes[key] = NodeInfo(
            node_token=ndata["node_token"],
            document_id=ndata["document_id"],
        )

    state.skill_folder_nodes = data.get("skill_folder_nodes", {})

    for node_key in ("models_node", "bindings_node", "dashboard_node"):
        ndata = data.get(node_key)
        if ndata:
            setattr(state, node_key, NodeInfo(
                node_token=ndata["node_token"],
                document_id=ndata["document_id"],
            ))

    return state


def save_state(state: SyncState) -> None:
    """Save sync state to disk."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)

    state.last_sync = datetime.now(timezone.utc).isoformat()

    def _node_dict(node: NodeInfo) -> dict:
        return {"node_token": node.node_token, "document_id": node.document_id}

    data: dict[str, Any] = {
        "last_sync": state.last_sync,
        "config_hash": state.config_hash,
        "space_id": state.space_id,
        "parent_node_token": state.parent_node_token,
        "agent_nodes": {
            aid: _node_dict(n) for aid, n in state.agent_nodes.items()
        },
        "file_nodes": {
            path: {
                "mtime": fn.mtime,
                "node_token": fn.node_token,
                "document_id": fn.document_id,
            }
            for path, fn in state.file_nodes.items()
        },
        "skill_nodes": {
            key: _node_dict(n) for key, n in state.skill_nodes.items()
        },
        "skill_folder_nodes": state.skill_folder_nodes,
        "models_node": _node_dict(state.models_node) if state.models_node else None,
        "bindings_node": _node_dict(state.bindings_node) if state.bindings_node else None,
        "dashboard_node": _node_dict(state.dashboard_node) if state.dashboard_node else None,
        "sync_enabled": state.sync_enabled,
    }

    STATE_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def compute_config_hash(config_path: Path) -> str:
    """Compute SHA-256 hash of the config file."""
    content = config_path.read_bytes()
    return "sha256:" + hashlib.sha256(content).hexdigest()


def is_file_changed(state: SyncState, file_path: str, current_mtime: float) -> bool:
    """Check if a file has changed since last sync."""
    if file_path not in state.file_nodes:
        return True
    return state.file_nodes[file_path].mtime < current_mtime


def is_initialized(state: SyncState) -> bool:
    """Check if the wiki space has been configured."""
    return bool(state.space_id)
