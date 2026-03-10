"""Convert Markdown text to Feishu DocX block objects.

Supports: headings, paragraphs, bullet lists, numbered lists, code blocks,
blockquotes/callouts, horizontal rules, bold, italic, code, links, strikethrough.

Feishu block types:
  2 = Text (paragraph)
  3 = Heading 1
  4 = Heading 2
  5 = Heading 3
  12 = Bullet list
  13 = Ordered list
  14 = Code block
  17 = Callout
  22 = Divider
"""

import re
from typing import Any

# Feishu text element limit
MAX_TEXT_LENGTH = 2000

# Code language mapping → Feishu language enum
LANG_MAP = {
    "": 1, "plain text": 1, "plaintext": 1, "text": 1,
    "abap": 2, "ada": 3, "apache": 4, "apex": 5,
    "assembly": 6, "bash": 7, "c": 8, "csharp": 9, "c#": 9,
    "cpp": 10, "c++": 10, "cobol": 11, "css": 12,
    "coffeescript": 13, "d": 14, "dart": 15, "delphi": 16,
    "django": 17, "dockerfile": 18, "elixir": 19, "erlang": 20,
    "fortran": 21, "foxpro": 22, "go": 23, "golang": 23,
    "groovy": 24, "html": 25, "htmlbars": 26, "http": 27,
    "haskell": 28, "json": 29, "java": 30, "javascript": 31,
    "js": 31, "julia": 32, "kotlin": 33, "latex": 34,
    "lisp": 35, "logo": 36, "lua": 37, "matlab": 38,
    "makefile": 39, "markdown": 40, "md": 40, "nginx": 41,
    "objective-c": 42, "objc": 42, "openedgeabl": 43,
    "php": 44, "perl": 45, "postscript": 46, "powershell": 47,
    "prolog": 48, "protobuf": 49, "python": 50, "py": 50,
    "r": 51, "rpg": 52, "ruby": 53, "rb": 53,
    "rust": 54, "rs": 54, "sas": 55, "scss": 56,
    "sql": 57, "scala": 58, "scheme": 59, "scratch": 60,
    "shell": 61, "sh": 61, "zsh": 61, "swift": 62,
    "thrift": 63, "typescript": 64, "ts": 64, "vbscript": 65,
    "visual basic": 66, "vb": 66, "xml": 67, "yaml": 68, "yml": 68,
    "toml": 1,
}


def _text_element(
    text: str,
    bold: bool = False,
    italic: bool = False,
    inline_code: bool = False,
    strikethrough: bool = False,
    link: str | None = None,
) -> dict[str, Any]:
    """Create a single Feishu text element (text_run)."""
    text = text[:MAX_TEXT_LENGTH]
    style: dict[str, Any] = {
        "bold": bold,
        "italic": italic,
        "strikethrough": strikethrough,
        "inline_code": inline_code,
    }
    if link:
        style["link"] = {"url": link}

    return {
        "text_run": {
            "content": text,
            "text_element_style": style,
        }
    }


def _parse_inline(text: str) -> list[dict[str, Any]]:
    """Convert inline markdown to Feishu text elements array."""
    elements: list[dict[str, Any]] = []
    if not text:
        return elements

    patterns = [
        (r'\[([^\]]+)\]\(([^)]+)\)', 'link'),
        (r'`([^`]+)`', 'code'),
        (r'\*\*\*(.+?)\*\*\*', 'bold_italic'),
        (r'___(.+?)___', 'bold_italic'),
        (r'\*\*(.+?)\*\*', 'bold'),
        (r'__(.+?)__', 'bold'),
        (r'\*(.+?)\*', 'italic'),
        (r'_(.+?)_', 'italic'),
        (r'~~(.+?)~~', 'strikethrough'),
    ]

    combined = '|'.join(f'(?P<t{i}>{p[0]})' for i, p in enumerate(patterns))
    pos = 0

    for m in re.finditer(combined, text):
        if m.start() > pos:
            plain = text[pos:m.start()]
            if plain:
                elements.append(_text_element(plain))

        for i, (pattern, ptype) in enumerate(patterns):
            group_name = f't{i}'
            if m.group(group_name) is not None:
                inner_match = re.match(pattern, m.group(group_name))
                if inner_match:
                    if ptype == 'link':
                        elements.append(_text_element(
                            inner_match.group(1), link=inner_match.group(2),
                        ))
                    elif ptype == 'code':
                        elements.append(_text_element(
                            inner_match.group(1), inline_code=True,
                        ))
                    elif ptype == 'bold_italic':
                        elements.append(_text_element(
                            inner_match.group(1), bold=True, italic=True,
                        ))
                    elif ptype == 'bold':
                        elements.append(_text_element(
                            inner_match.group(1), bold=True,
                        ))
                    elif ptype == 'italic':
                        elements.append(_text_element(
                            inner_match.group(1), italic=True,
                        ))
                    elif ptype == 'strikethrough':
                        elements.append(_text_element(
                            inner_match.group(1), strikethrough=True,
                        ))
                break
        pos = m.end()

    if pos < len(text):
        remaining = text[pos:]
        if remaining:
            elements.append(_text_element(remaining))

    return elements if elements else [_text_element(text)]


def _text_block(text: str) -> dict[str, Any]:
    """Create a paragraph (text) block."""
    return {
        "block_type": 2,
        "text": {"elements": _parse_inline(text)},
    }


def _heading_block(level: int, text: str) -> dict[str, Any]:
    """Create a heading block (level 1-3 → block_type 3-5)."""
    level = min(max(level, 1), 3)
    block_type = level + 2  # h1=3, h2=4, h3=5
    key = f"heading{level}"
    return {
        "block_type": block_type,
        key: {"elements": _parse_inline(text)},
    }


def _bullet_block(text: str) -> dict[str, Any]:
    """Create a bullet list item block."""
    return {
        "block_type": 12,
        "bullet": {"elements": _parse_inline(text)},
    }


def _ordered_block(text: str) -> dict[str, Any]:
    """Create an ordered list item block."""
    return {
        "block_type": 13,
        "ordered": {"elements": _parse_inline(text)},
    }


def _code_block(code: str, language: str = "") -> dict[str, Any]:
    """Create a code block."""
    lang_id = LANG_MAP.get(language.lower().strip(), 1)
    return {
        "block_type": 14,
        "code": {
            "elements": [_text_element(code[:MAX_TEXT_LENGTH])],
            "style": {"language": lang_id},
        },
    }


def _divider_block() -> dict[str, Any]:
    """Create a divider block."""
    return {
        "block_type": 22,
        "divider": {},
    }


def _quote_block(text: str) -> dict[str, Any]:
    """Create a quote as italic text with "❝" prefix.

    Feishu's callout (type 17) and quote_container (type 34) are container
    blocks that require multi-step creation.  To keep the flat-batch
    architecture simple, we render blockquotes as styled paragraphs.
    """
    elements = [_text_element("❝ ", italic=True)]
    elements.extend(
        _text_element(
            e["text_run"]["content"],
            bold=e["text_run"]["text_element_style"].get("bold", False),
            italic=True,
            inline_code=e["text_run"]["text_element_style"].get("inline_code", False),
            strikethrough=e["text_run"]["text_element_style"].get("strikethrough", False),
            link=e["text_run"]["text_element_style"].get("link", {}).get("url"),
        )
        for e in _parse_inline(text)
        if "text_run" in e
    )
    return {
        "block_type": 2,
        "text": {"elements": elements},
    }


def markdown_to_feishu_blocks(md: str) -> list[dict[str, Any]]:
    """Convert a Markdown string to a list of Feishu DocX blocks."""
    blocks: list[dict[str, Any]] = []
    lines = md.split("\n")
    i = 0

    while i < len(lines):
        line = lines[i]

        # Code block (fenced)
        if line.strip().startswith("```"):
            lang = line.strip().removeprefix("```").strip()
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            blocks.append(_code_block("\n".join(code_lines), lang))
            i += 1  # skip closing ```
            continue

        # Heading
        heading_match = re.match(r'^(#{1,3})\s+(.+)', line)
        if heading_match:
            level = len(heading_match.group(1))
            blocks.append(_heading_block(level, heading_match.group(2)))
            i += 1
            continue

        # Horizontal rule
        if re.match(r'^(-{3,}|\*{3,}|_{3,})\s*$', line.strip()):
            blocks.append(_divider_block())
            i += 1
            continue

        # Bullet list
        bullet_match = re.match(r'^[\s]*[-*+]\s+(.+)', line)
        if bullet_match:
            blocks.append(_bullet_block(bullet_match.group(1)))
            i += 1
            continue

        # Numbered list
        num_match = re.match(r'^[\s]*\d+\.\s+(.+)', line)
        if num_match:
            blocks.append(_ordered_block(num_match.group(1)))
            i += 1
            continue

        # Blockquote
        quote_match = re.match(r'^>\s*(.*)', line)
        if quote_match:
            blocks.append(_quote_block(quote_match.group(1)))
            i += 1
            continue

        # Empty line - skip
        if not line.strip():
            i += 1
            continue

        # Regular paragraph
        blocks.append(_text_block(line))
        i += 1

    return blocks
