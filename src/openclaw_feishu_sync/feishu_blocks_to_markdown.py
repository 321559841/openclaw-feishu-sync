"""Convert Feishu DocX block objects back to Markdown text.

Reverse of markdown_to_feishu_blocks.py - handles: headings, paragraphs,
bullet lists, numbered lists, code blocks, callouts, dividers,
and inline formatting (bold, italic, code, links, strikethrough).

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

from typing import Any

# Reverse language map: Feishu lang enum → name
LANG_REVERSE_MAP = {
    1: "", 2: "abap", 3: "ada", 4: "apache", 5: "apex",
    6: "assembly", 7: "bash", 8: "c", 9: "csharp", 10: "cpp",
    11: "cobol", 12: "css", 13: "coffeescript", 14: "d", 15: "dart",
    16: "delphi", 17: "django", 18: "dockerfile", 19: "elixir", 20: "erlang",
    21: "fortran", 22: "foxpro", 23: "go", 24: "groovy", 25: "html",
    26: "htmlbars", 27: "http", 28: "haskell", 29: "json", 30: "java",
    31: "javascript", 32: "julia", 33: "kotlin", 34: "latex", 35: "lisp",
    36: "logo", 37: "lua", 38: "matlab", 39: "makefile", 40: "markdown",
    41: "nginx", 42: "objective-c", 43: "openedgeabl", 44: "php", 45: "perl",
    46: "postscript", 47: "powershell", 48: "prolog", 49: "protobuf", 50: "python",
    51: "r", 52: "rpg", 53: "ruby", 54: "rust", 55: "sas",
    56: "scss", 57: "sql", 58: "scala", 59: "scheme", 60: "scratch",
    61: "shell", 62: "swift", 63: "thrift", 64: "typescript", 65: "vbscript",
    66: "visual basic", 67: "xml", 68: "yaml",
}


def _elements_to_md(elements: list[dict[str, Any]]) -> str:
    """Convert Feishu text elements array to inline Markdown."""
    parts: list[str] = []

    for elem in elements:
        text_run = elem.get("text_run")
        if not text_run:
            continue

        content = text_run.get("content", "")
        if not content:
            continue

        style = text_run.get("text_element_style", {})
        result = content

        if style.get("inline_code"):
            result = f"`{result}`"
        if style.get("bold") and style.get("italic"):
            result = f"***{result}***"
        elif style.get("bold"):
            result = f"**{result}**"
        elif style.get("italic"):
            result = f"*{result}*"
        if style.get("strikethrough"):
            result = f"~~{result}~~"

        link = style.get("link")
        if link and link.get("url"):
            result = f"[{result}]({link['url']})"

        parts.append(result)

    return "".join(parts)


def feishu_blocks_to_markdown(blocks: list[dict[str, Any]]) -> str:
    """Convert a list of Feishu DocX blocks to a Markdown string."""
    lines: list[str] = []

    for block in blocks:
        block_type = block.get("block_type", 0)

        # Heading 1
        if block_type == 3:
            data = block.get("heading1", {})
            text = _elements_to_md(data.get("elements", []))
            lines.append(f"# {text}")
            lines.append("")

        # Heading 2
        elif block_type == 4:
            data = block.get("heading2", {})
            text = _elements_to_md(data.get("elements", []))
            lines.append(f"## {text}")
            lines.append("")

        # Heading 3
        elif block_type == 5:
            data = block.get("heading3", {})
            text = _elements_to_md(data.get("elements", []))
            lines.append(f"### {text}")
            lines.append("")

        # Text (paragraph)
        elif block_type == 2:
            data = block.get("text", {})
            text = _elements_to_md(data.get("elements", []))
            lines.append(text)
            lines.append("")

        # Bullet list
        elif block_type == 12:
            data = block.get("bullet", {})
            text = _elements_to_md(data.get("elements", []))
            lines.append(f"- {text}")

        # Ordered list
        elif block_type == 13:
            data = block.get("ordered", {})
            text = _elements_to_md(data.get("elements", []))
            lines.append(f"1. {text}")

        # Code block
        elif block_type == 14:
            data = block.get("code", {})
            elements = data.get("elements", [])
            code_text = "".join(
                e.get("text_run", {}).get("content", "")
                for e in elements
            )
            style = data.get("style", {})
            lang_id = style.get("language", 1)
            lang_name = LANG_REVERSE_MAP.get(lang_id, "")
            lines.append(f"```{lang_name}")
            lines.append(code_text)
            lines.append("```")
            lines.append("")

        # Callout (used for quotes and callouts)
        elif block_type == 17:
            data = block.get("callout", {})
            text = _elements_to_md(data.get("elements", []))
            emoji_id = data.get("emoji_id", "")
            # If it was a quote (speech_balloon), render as blockquote
            if emoji_id == "speech_balloon":
                for quote_line in text.split("\n"):
                    lines.append(f"> {quote_line}")
            else:
                # Callout with emoji prefix
                for i, callout_line in enumerate(text.split("\n")):
                    if i == 0 and emoji_id:
                        lines.append(f"> {callout_line}")
                    else:
                        lines.append(f"> {callout_line}")
            lines.append("")

        # Divider
        elif block_type == 22:
            lines.append("---")
            lines.append("")

        # Table
        elif block_type == 25:
            table_data = block.get("table", {})
            rows = table_data.get("cells", [])
            # Tables in Feishu are complex nested structures;
            # fall back to reading children blocks if available
            children = block.get("children", [])
            if children:
                for row_idx, row_block in enumerate(children):
                    row_cells = row_block.get("table_row", {}).get("cells", [])
                    cell_texts = [_elements_to_md(cell) for cell in row_cells]
                    lines.append(f"| {' | '.join(cell_texts)} |")
                    if row_idx == 0:
                        lines.append(f"| {' | '.join(['---'] * len(cell_texts))} |")
                lines.append("")

        # Fallback: try to extract text from any block with elements
        else:
            for key in ("text", "heading1", "heading2", "heading3",
                        "bullet", "ordered"):
                data = block.get(key, {})
                if "elements" in data:
                    text = _elements_to_md(data["elements"])
                    if text:
                        lines.append(text)
                        lines.append("")
                    break

    # Clean up
    result = "\n".join(lines)
    while "\n\n\n" in result:
        result = result.replace("\n\n\n", "\n\n")
    return result.strip() + "\n" if result.strip() else ""
