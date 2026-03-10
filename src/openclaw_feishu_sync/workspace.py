"""Read workspace soul files and skills."""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# Soul file types and their corresponding filenames
SOUL_FILE_TYPES = {
    "soul": "SOUL.md",
    "instructions": "AGENTS.md",
    "tools": "TOOLS.md",
    "identity": "IDENTITY.md",
    "user": "USER.md",
    "heartbeat": "HEARTBEAT.md",
    "bootstrap": "BOOTSTRAP.md",
    "memory": "MEMORY.md",
}


@dataclass
class SoulFile:
    file_type: str  # soul, instructions, tools, identity, user, heartbeat
    file_name: str
    file_path: str
    content: str
    mtime: float
    parsed_fields: dict[str, str] = field(default_factory=dict)


@dataclass
class SkillInfo:
    name: str
    description: str
    skill_path: str
    content: str
    source: str = ""


@dataclass
class WorkspaceData:
    agent_id: str
    workspace_path: str
    soul_files: list[SoulFile] = field(default_factory=list)
    skills: list[SkillInfo] = field(default_factory=list)


def _parse_identity_fields(content: str) -> dict[str, str]:
    """Extract structured fields from IDENTITY.md."""
    fields = {}
    patterns = {
        "name": r"\*\*Name:\*\*\s*(.*)",
        "creature": r"\*\*Creature:\*\*\s*(.*)",
        "vibe": r"\*\*Vibe:\*\*\s*(.*)",
        "emoji": r"\*\*Emoji:\*\*\s*(.*)",
    }
    for key, pattern in patterns.items():
        m = re.search(pattern, content)
        if m:
            val = m.group(1).strip()
            if val and not val.startswith("_"):
                fields[key] = val
    return fields


def _parse_user_fields(content: str) -> dict[str, str]:
    """Extract structured fields from USER.md."""
    fields = {}
    patterns = {
        "user_name": r"\*\*Name:\*\*\s*(.*)",
        "call_them": r"\*\*What to call them:\*\*\s*(.*)",
        "timezone": r"\*\*Timezone:\*\*\s*(.*)",
    }
    for key, pattern in patterns.items():
        m = re.search(pattern, content)
        if m:
            val = m.group(1).strip()
            if val and not val.startswith("_"):
                fields[key] = val
    return fields


def _has_tasks(content: str) -> bool:
    """Check if HEARTBEAT.md has non-comment content."""
    for line in content.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return True
    return False


def _parse_skill_frontmatter(content: str) -> dict[str, str]:
    """Parse YAML frontmatter from SKILL.md."""
    fields: dict[str, str] = {}
    if not content.startswith("---"):
        return fields
    parts = content.split("---", 2)
    if len(parts) < 3:
        return fields
    for line in parts[1].strip().splitlines():
        if ":" in line:
            key, _, val = line.partition(":")
            fields[key.strip()] = val.strip()
    return fields


def read_workspace(agent_id: str, workspace_path: str) -> WorkspaceData:
    """Read all soul files and skills from an agent's workspace."""
    ws = Path(workspace_path)
    data = WorkspaceData(agent_id=agent_id, workspace_path=workspace_path)

    # Read soul files
    for file_type, file_name in SOUL_FILE_TYPES.items():
        fp = ws / file_name
        if not fp.exists():
            continue
        content = fp.read_text(encoding="utf-8")
        parsed = {}
        if file_type == "identity":
            parsed = _parse_identity_fields(content)
        elif file_type == "user":
            parsed = _parse_user_fields(content)
        elif file_type == "heartbeat":
            parsed = {"has_tasks": str(_has_tasks(content))}

        data.soul_files.append(SoulFile(
            file_type=file_type,
            file_name=file_name,
            file_path=str(fp),
            content=content,
            mtime=fp.stat().st_mtime,
            parsed_fields=parsed,
        ))

    # Read skills
    skills_dir = ws / "skills"
    if skills_dir.is_dir():
        for skill_dir in sorted(skills_dir.iterdir()):
            if not skill_dir.is_dir():
                continue
            skill_md = skill_dir / "SKILL.md"
            if not skill_md.exists():
                continue
            content = skill_md.read_text(encoding="utf-8")
            fm = _parse_skill_frontmatter(content)
            source = ""
            origin_file = skill_dir / ".clawhub" / "origin.json"
            if origin_file.exists():
                import json
                try:
                    origin = json.loads(origin_file.read_text(encoding="utf-8"))
                    source = origin.get("url", origin.get("source", ""))
                except Exception:
                    pass

            data.skills.append(SkillInfo(
                name=fm.get("name", skill_dir.name),
                description=fm.get("description", ""),
                skill_path=str(skill_dir),
                content=content,
                source=source,
            ))

    return data
