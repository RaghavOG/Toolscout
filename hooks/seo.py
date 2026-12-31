"""MkDocs hook: a description for every page, and llms.txt for language models.

sitemap.xml is written by MkDocs itself, from site_url.
"""

import re
from pathlib import Path

_pages: dict[str, tuple[str, str, str]] = {}  # source path -> (title, description, markdown)
_SNIPPET = re.compile(r'^--8<--\s+"([^"]+)"\s*$', re.MULTILINE)
_ROOT = Path(__file__).resolve().parent.parent


def on_pre_build(config, **kwargs):
    _pages.clear()


def _first_paragraph(markdown: str) -> str:
    for block in re.split(r"\n\s*\n", markdown):
        text = block.strip()
        if not text or text[0] in "#<|`!>-*:[{" or text[0].isdigit():
            continue
        text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
        text = " ".join(re.sub(r"[`*_]", "", text).split())
        if len(text) > 160:
            text = text[:157].rsplit(" ", 1)[0] + "..."
        return text
    return ""


def on_page_markdown(markdown, page, config, files, **kwargs):
    full = _SNIPPET.sub(lambda m: (_ROOT / m[1]).read_text(encoding="utf-8"), markdown)
    if not page.meta.get("description"):
        if found := _first_paragraph(full):
            page.meta["description"] = found
    title = page.meta.get("title") or page.title or page.file.src_uri
    _pages[page.file.src_uri] = (str(title), page.meta.get("description", ""), full)
    return markdown


def _nav_order(items):
    for item in items:
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            for value in item.values():
                yield from _nav_order(value if isinstance(value, list) else [value])


def on_post_build(config, **kwargs):
    site = config["site_url"].rstrip("/") + "/"
    links, full = [], []
    for source in _nav_order(config["nav"]):
        if source not in _pages:
            continue
        title, description, markdown = _pages[source]
        path = re.sub(r"(^|/)index\.md$", r"\1", source)
        url = site + (path[:-3] + "/" if path.endswith(".md") else path)
        links.append(f"- [{title}]({url})" + (f": {description}" if description else ""))
        full.append(f"<!-- {url} -->\n\n{markdown.strip()}\n")
    head = (f"# ToolScout\n\n> {config['site_description']}\n\n"
            "Install with `pip install toolscout` (Python 3.12 or newer). The agent sees four MCP tools: search_tools, "
            "load_tool, call_tool and get_call. Source: https://github.com/RaghavOG/Toolscout\n\n")
    out = Path(config["site_dir"])
    (out / "llms.txt").write_text(head + "## Documentation\n\n" + "\n".join(links) +
                                  f"\n\n## Optional\n\n- [All pages in one file]({site}llms-full.txt)\n",
                                  encoding="utf-8", newline="\n")
    (out / "llms-full.txt").write_text(head + "\n---\n\n".join(full), encoding="utf-8", newline="\n")
