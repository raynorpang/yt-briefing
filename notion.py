"""
Notion API integration — build a daily digest page with one toggle per video.

Notion API limits to be aware of:
  - Max 100 blocks per append_block_children call
  - Max 2000 chars per rich_text element
  - Page title max 2000 chars
"""

import os
import textwrap
from datetime import datetime, timezone

import requests

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"
RICH_TEXT_LIMIT = 1990  # leave headroom below 2000
BLOCKS_PER_REQUEST = 90  # leave headroom below 100


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Notion-Version": NOTION_VERSION,
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def publish_digest(videos: list[dict], briefings: list[str], notion_token: str,
                   parent_page_id: str, run_date: datetime | None = None) -> str:
    """
    Create a Notion page for today's digest and populate it with video sections.
    Returns the URL of the created page.
    """
    if run_date is None:
        run_date = datetime.now(timezone.utc)

    date_str = run_date.strftime("%B %-d, %Y")
    page_title = f"YT Briefing — {date_str}"

    # Create the parent page
    page_id = _create_page(notion_token, parent_page_id, page_title)

    # Summary header block
    summary_text = (
        f"{len(videos)} video{'s' if len(videos) != 1 else ''} processed"
        + (f" from {_count_channels(videos)} channel{'s' if _count_channels(videos) != 1 else ''}"
           if videos else "")
    )
    _append_blocks(notion_token, page_id, [
        _heading_block(2, summary_text),
        _divider_block(),
    ])

    # One toggle per video
    for video, briefing_md in zip(videos, briefings):
        toggle_children = _briefing_to_blocks(video, briefing_md)
        toggle = _toggle_block(video["title"], toggle_children)
        _append_blocks(notion_token, page_id, [toggle])

    return f"https://www.notion.so/{page_id.replace('-', '')}"


# ---------------------------------------------------------------------------
# Page creation
# ---------------------------------------------------------------------------

def _normalize_page_id(page_id: str) -> str:
    """Accept a full Notion URL, title-prefixed ID, or bare 32-char hex ID."""
    # Strip URL prefix if present
    page_id = page_id.split("notion.so/")[-1].split("?")[0]
    # The ID is always the last 32 hex chars (may be preceded by title-)
    import re
    m = re.search(r"([0-9a-f]{32})$", page_id.replace("-", ""))
    return m.group(1) if m else page_id


def _create_page(token: str, parent_id: str, title: str) -> str:
    parent_id = _normalize_page_id(parent_id)
    payload = {
        "parent": {"page_id": parent_id},
        "properties": {
            "title": {
                "title": [{"type": "text", "text": {"content": title[:RICH_TEXT_LIMIT]}}]
            }
        },
    }
    resp = requests.post(f"{NOTION_API}/pages", json=payload, headers=_headers(token))
    resp.raise_for_status()
    return resp.json()["id"]


# ---------------------------------------------------------------------------
# Block appending (handles Notion's 100-block limit)
# ---------------------------------------------------------------------------

def _append_blocks(token: str, block_id: str, blocks: list[dict]) -> None:
    """Append blocks in batches to respect Notion's per-request limit."""
    for i in range(0, max(len(blocks), 1), BLOCKS_PER_REQUEST):
        batch = blocks[i: i + BLOCKS_PER_REQUEST]
        if not batch:
            continue
        resp = requests.patch(
            f"{NOTION_API}/blocks/{block_id}/children",
            json={"children": batch},
            headers=_headers(token),
        )
        resp.raise_for_status()


# ---------------------------------------------------------------------------
# Briefing markdown → Notion blocks
# ---------------------------------------------------------------------------

def _briefing_to_blocks(video: dict, briefing_md: str) -> list[dict]:
    """Convert a video + its briefing markdown into Notion block objects."""
    blocks: list[dict] = []

    # Metadata line
    published = video.get("published")
    pub_str = published.strftime("%Y-%m-%d") if published else "unknown"
    meta = f"Channel: {video['channel_name']}  |  Published: {pub_str}  |  {video['url']}"
    blocks.append(_paragraph_block(meta))
    blocks.append(_divider_block())

    # Convert markdown sections to Notion blocks
    blocks.extend(_md_to_blocks(briefing_md))

    return blocks


def _md_to_blocks(md: str) -> list[dict]:
    """
    Simple markdown → Notion blocks converter.
    Handles: ## headings, ### headings, - bullet items, and paragraphs.
    Does NOT attempt to render inline formatting (bold/italic) — kept plain.
    """
    blocks: list[dict] = []
    for line in md.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("### "):
            blocks.append(_heading_block(3, stripped[4:]))
        elif stripped.startswith("## "):
            blocks.append(_heading_block(2, stripped[3:]))
        elif stripped.startswith("# "):
            blocks.append(_heading_block(1, stripped[2:]))
        elif stripped.startswith("- ") or stripped.startswith("* "):
            blocks.append(_bullet_block(stripped[2:]))
        else:
            # Long paragraphs need to be chunked
            for chunk in _chunk_text(stripped, RICH_TEXT_LIMIT):
                blocks.append(_paragraph_block(chunk))
    return blocks


def _chunk_text(text: str, limit: int) -> list[str]:
    """Split text into chunks no longer than `limit` characters."""
    return textwrap.wrap(text, limit, break_long_words=True, break_on_hyphens=False) or [text]


# ---------------------------------------------------------------------------
# Block constructors
# ---------------------------------------------------------------------------

def _rich_text(content: str) -> list[dict]:
    return [{"type": "text", "text": {"content": content[:RICH_TEXT_LIMIT]}}]


def _toggle_block(title: str, children: list[dict]) -> dict:
    return {
        "object": "block",
        "type": "toggle",
        "toggle": {
            "rich_text": _rich_text(title),
            "children": children,
        },
    }


def _heading_block(level: int, text: str) -> dict:
    key = f"heading_{level}"
    return {
        "object": "block",
        "type": key,
        key: {"rich_text": _rich_text(text)},
    }


def _paragraph_block(text: str) -> dict:
    return {
        "object": "block",
        "type": "paragraph",
        "paragraph": {"rich_text": _rich_text(text)},
    }


def _bullet_block(text: str) -> dict:
    return {
        "object": "block",
        "type": "bulleted_list_item",
        "bulleted_list_item": {"rich_text": _rich_text(text)},
    }


def _divider_block() -> dict:
    return {"object": "block", "type": "divider", "divider": {}}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _count_channels(videos: list[dict]) -> int:
    return len({v["channel_name"] for v in videos})
