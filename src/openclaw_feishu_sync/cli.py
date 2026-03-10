"""CLI entry point for openclaw-feishu sync tool."""

from pathlib import Path

import typer
from dotenv import load_dotenv

app = typer.Typer(
    name="openclaw-feishu",
    help="Sync OpenClaw agent configuration and soul files to/from Feishu Wiki.",
)


def _get_env():
    """Load environment and return (app_id, app_secret, openclaw_dir)."""
    import os

    load_dotenv()
    app_id = os.environ.get("FEISHU_APP_ID", "")
    app_secret = os.environ.get("FEISHU_APP_SECRET", "")
    if not app_id or not app_secret:
        typer.echo(
            "Error: FEISHU_APP_ID and FEISHU_APP_SECRET must be set. "
            "Set them in .env or environment.",
            err=True,
        )
        raise typer.Exit(1)
    openclaw_dir = Path(os.environ.get("OPENCLAW_DIR", "~/.openclaw")).expanduser()
    if not openclaw_dir.exists():
        typer.echo(f"Error: OpenClaw directory not found: {openclaw_dir}", err=True)
        raise typer.Exit(1)
    return app_id, app_secret, openclaw_dir


@app.command()
def init(
    space_id: str = typer.Option(
        ...,
        "--space-id",
        help="Feishu Wiki space ID to create nodes under.",
    ),
    parent_node: str = typer.Option(
        None,
        "--parent-node",
        help="Parent node token (optional, uses space root if not set).",
    ),
):
    """Initialize: create wiki structure in a Feishu Wiki space."""
    app_id, app_secret, openclaw_dir = _get_env()

    from .config import parse_config
    from .feishu_api import FeishuAPI
    from .state import SyncState, save_state

    api = FeishuAPI(app_id, app_secret)
    state = SyncState(space_id=space_id, parent_node_token=parent_node or "")

    config = parse_config(openclaw_dir)

    typer.echo(f"Initializing Feishu Wiki space: {space_id}")
    if parent_node:
        typer.echo(f"  Parent node: {parent_node}")

    # 1. Sync agents (create agent nodes)
    typer.echo("\nCreating Agent nodes...")
    from .sync_agents import sync_agents
    agent_nodes, sync_enabled_ids = sync_agents(api, config, state)

    # 2. Sync soul files and skills for each agent
    from .workspace import read_workspace
    from .sync_soul_files import sync_soul_files
    from .sync_skills import sync_skills

    for agent in config.agents:
        agent_node = agent_nodes.get(agent.id)
        if not agent_node:
            continue

        typer.echo(f"\nSyncing workspace: {agent.name}...")
        ws_data = read_workspace(agent.id, agent.workspace)
        sync_soul_files(api, agent, ws_data, state, agent_node, force=True)
        sync_skills(api, agent, ws_data, state, agent_node)

    # 3. Sync models
    typer.echo("\nCreating Models document...")
    from .sync_models import sync_models
    sync_models(api, config, state)

    # 4. Sync bindings
    typer.echo("\nCreating Bindings document...")
    from .sync_bindings import sync_bindings
    sync_bindings(api, config, state, sync_enabled_ids)

    # 5. Create dashboard
    typer.echo("\nCreating Dashboard page...")
    from .sync_dashboard import sync_dashboard
    sync_dashboard(api, config, state)

    save_state(state)

    node_count = (
        len(state.agent_nodes) + len(state.file_nodes) +
        len(state.skill_nodes) + 3  # models, bindings, dashboard
    )
    typer.echo(f"\n✅ Initialization complete! {node_count} wiki nodes created.")
    typer.echo(f"State saved to ~/.openclaw-feishu-sync/state.json")
    typer.echo(f"\nRun 'openclaw-feishu sync' to update data.")


@app.command()
def sync(
    only: str = typer.Option(
        None,
        "--only",
        help="Only sync specific type: agents|soul|instructions|tools|identity|user|heartbeat|bootstrap|memory|skills|models|bindings",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Force full sync, ignoring mtime cache.",
    ),
):
    """Sync local OpenClaw data to Feishu Wiki."""
    app_id, app_secret, openclaw_dir = _get_env()

    from .config import parse_config
    from .feishu_api import FeishuAPI
    from .state import (
        compute_config_hash,
        is_initialized,
        load_state,
        save_state,
    )
    from .workspace import read_workspace

    state = load_state()
    if not is_initialized(state):
        typer.echo("Error: Not initialized. Run 'openclaw-feishu init' first.", err=True)
        raise typer.Exit(1)

    api = FeishuAPI(app_id, app_secret)
    config = parse_config(openclaw_dir)

    # Check config hash for changes
    config_hash = compute_config_hash(openclaw_dir / "openclaw.json")
    config_changed = force or config_hash != state.config_hash
    state.config_hash = config_hash

    sync_targets = set()
    if only:
        sync_targets.add(only)
    else:
        sync_targets = {
            "agents", "soul", "instructions", "tools", "identity",
            "user", "heartbeat", "bootstrap", "memory",
            "skills", "models", "bindings", "dashboard",
        }

    # 1. Sync agents (always first)
    agent_nodes = state.agent_nodes
    sync_enabled_ids: set[str] = set(a.id for a in config.agents)
    if "agents" in sync_targets or config_changed:
        typer.echo("Syncing Agents...")
        from .sync_agents import sync_agents
        agent_nodes, sync_enabled_ids = sync_agents(api, config, state)

    # 2. Sync soul files and skills per agent
    soul_types = {
        "soul", "instructions", "tools", "identity",
        "user", "heartbeat", "bootstrap", "memory",
    }
    need_soul = bool(sync_targets & soul_types) or "skills" in sync_targets

    if need_soul:
        from .sync_soul_files import sync_soul_files
        from .sync_skills import sync_skills

        for agent in config.agents:
            if agent.id not in sync_enabled_ids:
                typer.echo(f"\n⏭ Skipping {agent.name} (Sync Enabled = off)")
                continue

            agent_node = agent_nodes.get(agent.id)
            if not agent_node:
                typer.echo(f"  ⚠ Agent node not found for {agent.id}, skipping")
                continue

            typer.echo(f"\nSyncing workspace: {agent.name}...")
            ws_data = read_workspace(agent.id, agent.workspace)

            # Soul files
            if sync_targets & soul_types:
                if only and only in soul_types:
                    ws_data.soul_files = [
                        sf for sf in ws_data.soul_files if sf.file_type == only
                    ]
                sync_soul_files(api, agent, ws_data, state, agent_node, force=force)

            # Skills
            if "skills" in sync_targets:
                sync_skills(api, agent, ws_data, state, agent_node)

    # 3. Sync models
    if "models" in sync_targets and config_changed:
        typer.echo("\nSyncing Models...")
        from .sync_models import sync_models
        sync_models(api, config, state)

    # 4. Sync bindings
    if "bindings" in sync_targets and config_changed:
        typer.echo("\nSyncing Bindings...")
        from .sync_bindings import sync_bindings
        sync_bindings(api, config, state, sync_enabled_ids)

    # 5. Update dashboard
    if "dashboard" in sync_targets:
        typer.echo("\nSyncing Dashboard...")
        from .sync_dashboard import sync_dashboard
        sync_dashboard(api, config, state)

    save_state(state)
    typer.echo(f"\n✅ Sync complete!")


@app.command()
def pull(
    only: str = typer.Option(
        None,
        "--only",
        help="Only pull specific type: agents|soul|instructions|tools|identity|user|heartbeat|bootstrap|memory|skills|models|bindings",
    ),
    skip_models: bool = typer.Option(
        False,
        "--skip-models",
        help="Skip pulling model configurations.",
    ),
    skip_bindings: bool = typer.Option(
        False,
        "--skip-bindings",
        help="Skip pulling binding configurations.",
    ),
):
    """Pull data from Feishu Wiki to local OpenClaw files (Feishu → Local)."""
    app_id, app_secret, openclaw_dir = _get_env()

    from .feishu_api import FeishuAPI
    from .pull import pull_all
    from .state import is_initialized, load_state

    state = load_state()
    if not is_initialized(state):
        typer.echo("Error: Not initialized. Run 'openclaw-feishu init' first.", err=True)
        raise typer.Exit(1)

    api = FeishuAPI(app_id, app_secret)

    skip: set[str] = set()
    if skip_models:
        skip.add("models")
    if skip_bindings:
        skip.add("bindings")

    typer.echo("Pulling from Feishu → Local...")
    pull_all(api, state, openclaw_dir, only=only, skip=skip)
    typer.echo(f"\n✅ Pull complete!")


@app.command(name="push")
def push(
    only: str = typer.Option(
        None,
        "--only",
        help="Only push specific type.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Force full sync, ignoring mtime cache.",
    ),
):
    """Push local OpenClaw data to Feishu Wiki (Local → Feishu). Alias for 'sync'."""
    sync(only=only, force=force)


@app.command()
def clone(
    space_id: str = typer.Option(
        ...,
        "--space-id",
        help="Feishu Wiki space ID where nodes already exist.",
    ),
    parent_node: str = typer.Option(
        None,
        "--parent-node",
        help="Parent node token (optional, uses space root if not set).",
    ),
    skip_models: bool = typer.Option(
        False,
        "--skip-models",
        help="Skip pulling model configurations.",
    ),
    skip_bindings: bool = typer.Option(
        False,
        "--skip-bindings",
        help="Skip pulling binding configurations.",
    ),
):
    """Clone config from Feishu Wiki to a new device.

    For new device setup: discovers existing wiki nodes, then pulls
    agents, soul files, and skills to overwrite the local initial config.

    Example:
        openclaw-feishu clone --space-id 7xxx
        openclaw-feishu clone --space-id 7xxx --parent-node wikcnXXX
    """
    app_id, app_secret, openclaw_dir = _get_env()

    from .feishu_api import FeishuAPI
    from .pull import pull_all
    from .state import NodeInfo, SyncState, save_state

    api = FeishuAPI(app_id, app_secret)

    # 1. Verify the wiki space exists by listing nodes
    typer.echo("Discovering wiki nodes on Feishu...")
    try:
        nodes = api.list_wiki_nodes(space_id, parent_node or None)
    except Exception as e:
        typer.echo(f"Error: Failed to access wiki space: {e}", err=True)
        raise typer.Exit(1)

    agent_count = sum(1 for n in nodes if "Agent:" in n.get("title", ""))
    if agent_count == 0:
        typer.echo(
            "Error: No agent nodes found in the wiki space.\n"
            "Make sure the space ID is correct and the app has access.",
            err=True,
        )
        raise typer.Exit(1)

    typer.echo(f"  Found {len(nodes)} nodes ({agent_count} agents)")

    # 2. Build state — also discover Models/Bindings nodes
    state = SyncState(space_id=space_id, parent_node_token=parent_node or "")
    for node in nodes:
        title = node.get("title", "")
        nt = node.get("node_token", "")
        dt = node.get("obj_token", "")
        if "Models" in title and nt and dt:
            state.models_node = NodeInfo(node_token=nt, document_id=dt)
        elif "Bindings" in title and nt and dt:
            state.bindings_node = NodeInfo(node_token=nt, document_id=dt)

    save_state(state)
    typer.echo("  State saved ✓")

    # 3. Pull everything
    skip: set[str] = set()
    if skip_models:
        skip.add("models")
    if skip_bindings:
        skip.add("bindings")

    typer.echo("\nPulling from Feishu → Local...")
    pull_all(api, state, openclaw_dir, skip=skip)

    typer.echo(f"\n✅ Clone complete! Your local config has been updated from Feishu.")


@app.command()
def migrate():
    """Migrate existing Feishu setup: verify and repair wiki structure.

    Run this to ensure all expected wiki nodes exist and are properly linked.
    """
    app_id, app_secret, openclaw_dir = _get_env()

    from .config import parse_config
    from .feishu_api import FeishuAPI
    from .state import is_initialized, load_state, save_state

    state = load_state()
    if not is_initialized(state):
        typer.echo("Error: Not initialized. Run 'openclaw-feishu init' first.", err=True)
        raise typer.Exit(1)

    api = FeishuAPI(app_id, app_secret)
    config = parse_config(openclaw_dir)
    changed = False

    # 1. Verify Models node
    if not state.models_node:
        typer.echo("  Creating Models document...")
        from .sync_models import sync_models
        sync_models(api, config, state)
        changed = True
    else:
        typer.echo("  ✓ Models document exists")

    # 2. Verify Bindings node
    if not state.bindings_node:
        typer.echo("  Creating Bindings document...")
        from .sync_bindings import sync_bindings
        sync_bindings(api, config, state)
        changed = True
    else:
        typer.echo("  ✓ Bindings document exists")

    # 3. Verify Dashboard node
    if not state.dashboard_node:
        typer.echo("  Creating Dashboard page...")
        from .sync_dashboard import sync_dashboard
        sync_dashboard(api, config, state)
        changed = True
    else:
        typer.echo("  ✓ Dashboard page exists")

    # 4. Verify all agents have nodes
    for agent in config.agents:
        if agent.id not in state.agent_nodes:
            typer.echo(f"  Creating missing agent node: {agent.name}...")
            from .sync_agents import sync_agents
            sync_agents(api, config, state)
            changed = True
            break
    else:
        typer.echo(f"  ✓ All {len(config.agents)} agent nodes exist")

    if changed:
        save_state(state)
        typer.echo(f"\n✅ Migration complete! State updated.")
    else:
        typer.echo(f"\n✅ Nothing to migrate — already up to date.")


@app.command()
def status():
    """Show current sync status."""
    from .state import is_initialized, load_state

    state = load_state()

    if not is_initialized(state):
        typer.echo("Status: NOT INITIALIZED")
        typer.echo("Run 'openclaw-feishu init --space-id <id>' first.")
        return

    typer.echo("Status: INITIALIZED ✓")
    typer.echo(f"Last sync: {state.last_sync or 'never'}")
    typer.echo(f"Wiki Space: {state.space_id}")
    if state.parent_node_token:
        typer.echo(f"Parent Node: {state.parent_node_token}")
    typer.echo(f"Config hash: {state.config_hash[:20]}..." if state.config_hash else "Config hash: (none)")

    typer.echo(f"\nAgent nodes ({len(state.agent_nodes)}):")
    for agent_id, node in state.agent_nodes.items():
        typer.echo(f"  {agent_id:20s} → {node.node_token[:12]}...")

    typer.echo(f"\nSoul files tracked: {len(state.file_nodes)}")
    for path, fn in state.file_nodes.items():
        short_path = Path(path).name
        typer.echo(f"  {short_path:20s} → {fn.node_token[:12]}...")

    typer.echo(f"Skills tracked: {len(state.skill_nodes)}")
    for key, node in state.skill_nodes.items():
        typer.echo(f"  {key:30s} → {node.node_token[:12]}...")

    if state.models_node:
        typer.echo(f"\nModels: {state.models_node.node_token[:12]}...")
    if state.bindings_node:
        typer.echo(f"Bindings: {state.bindings_node.node_token[:12]}...")
    if state.dashboard_node:
        typer.echo(f"Dashboard: {state.dashboard_node.node_token[:12]}...")


def main():
    app()


if __name__ == "__main__":
    main()
