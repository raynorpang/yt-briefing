"""
YouTube helpers:
  - Fetch channel RSS feed and return new videos since last_run
  - Fetch video duration from the YouTube page
  - Fetch transcript via youtube-transcript-api
  - Extract video metadata from a plain YouTube URL
"""

import logging
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import feedparser
import requests
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import CouldNotRetrieveTranscript, NoTranscriptFound

YOUTUBE_RSS = "https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"

logger = logging.getLogger(__name__)

_REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


# ---------------------------------------------------------------------------
# Video dataclass (plain dict)
# ---------------------------------------------------------------------------

def make_video(video_id: str, title: str, url: str, published: datetime,
               channel_name: str) -> dict:
    return {
        "id": video_id,
        "title": title,
        "url": url,
        "published": published,
        "channel_name": channel_name,
        "transcript": "",
    }


# ---------------------------------------------------------------------------
# RSS helpers
# ---------------------------------------------------------------------------

def fetch_new_videos(channel: dict, since: datetime | None) -> list[dict]:
    """
    Fetch the YouTube RSS feed for a channel and return videos published
    after `since`. If `since` is None, returns only the most recent video.
    """
    url = YOUTUBE_RSS.format(channel_id=channel["id"])
    feed = feedparser.parse(url)
    videos = []

    for entry in feed.entries:
        published = _parse_published(entry.get("published", ""))
        if published is None:
            continue
        if since is not None and published <= since:
            continue

        video_id = entry.get("yt_videoid", "")
        if not video_id:
            raw_id = entry.get("id", "")
            video_id = raw_id.split(":")[-1] if ":" in raw_id else raw_id

        videos.append(make_video(
            video_id=video_id,
            title=entry.get("title", "Untitled"),
            url=f"https://www.youtube.com/watch?v={video_id}",
            published=published,
            channel_name=channel["name"],
        ))

    videos.sort(key=lambda v: v["published"])
    return videos


def _parse_published(raw: str) -> datetime | None:
    if not raw:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            dt = datetime.strptime(raw, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# Duration helpers
# ---------------------------------------------------------------------------

def fetch_video_duration_seconds(video_id: str) -> int | None:
    """
    Fetch video duration by parsing the YouTube watch page.
    Returns duration in seconds, or None if it cannot be determined.
    """
    try:
        resp = requests.get(
            f"https://www.youtube.com/watch?v={video_id}",
            headers=_REQUEST_HEADERS,
            timeout=10,
        )
        m = re.search(r'"approxDurationMs":"(\d+)"', resp.text)
        if m:
            return int(m.group(1)) // 1000
        # Fallback: ISO 8601 duration from structured data
        m = re.search(r'"duration":"(PT[^"]+)"', resp.text)
        if m:
            return _parse_iso_duration(m.group(1))
    except Exception as e:
        logger.warning("Could not fetch duration for %s: %s", video_id, e)
    return None


def _parse_iso_duration(duration: str) -> int:
    """Convert ISO 8601 duration string (PT#H#M#S) to seconds."""
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", duration)
    if not m:
        return 0
    h, mins, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mins * 60 + s


# ---------------------------------------------------------------------------
# One-off URL helpers
# ---------------------------------------------------------------------------

def video_id_from_url(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.hostname in ("youtu.be",):
        return parsed.path.lstrip("/")
    if parsed.hostname in ("www.youtube.com", "youtube.com", "m.youtube.com"):
        qs = parse_qs(parsed.query)
        ids = qs.get("v", [])
        return ids[0] if ids else None
    return None


def fetch_video_from_url(url: str) -> dict | None:
    video_id = video_id_from_url(url)
    if not video_id:
        return None
    title = _fetch_title_oembed(video_id) or video_id
    return make_video(
        video_id=video_id,
        title=title,
        url=url,
        published=datetime.now(timezone.utc),
        channel_name="One-off",
    )


def _fetch_title_oembed(video_id: str) -> str | None:
    try:
        resp = requests.get(
            "https://www.youtube.com/oembed",
            params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            timeout=10,
        )
        if resp.ok:
            return resp.json().get("title")
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Transcript helpers
# ---------------------------------------------------------------------------

def fetch_transcript(video_id: str) -> str:
    entries = fetch_transcript_with_timestamps(video_id)
    return " ".join(e["text"] for e in entries)


def fetch_transcript_with_timestamps(video_id: str) -> list[dict]:
    """
    Returns a list of {start_sec, text} dicts.
    Tries English first, then falls back to any available language.
    """
    api = YouTubeTranscriptApi()
    try:
        transcript = api.fetch(video_id, languages=["en"])
    except (NoTranscriptFound, CouldNotRetrieveTranscript) as e:
        logger.warning("Primary transcript fetch failed for %s (%s: %s), trying fallback",
                       video_id, type(e).__name__, e)
        try:
            available = api.list(video_id)
            lang = next(iter(available)).language_code
            transcript = api.fetch(video_id, languages=[lang])
        except Exception as e2:
            logger.error("Fallback transcript fetch failed for %s: %s: %s",
                         video_id, type(e2).__name__, e2)
            return []
    except Exception as e:
        logger.error("Transcript fetch failed for %s: %s: %s", video_id, type(e).__name__, e)
        return []
    return [{"start_sec": s.start, "text": s.text} for s in transcript]
