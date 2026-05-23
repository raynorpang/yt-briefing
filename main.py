#!/usr/bin/env python3
"""
YT Briefing — local runner.

Usage:
  python main.py                        # process all new videos since last run
  python main.py --since 2026-05-01     # override the since date
  python main.py --video-url "https://www.youtube.com/watch?v=..."  # one video
  python main.py --dry-run              # print briefings to terminal, skip Notion

Videos shorter than 10 minutes are skipped automatically.

Required (set in .env):
  NOTION_TOKEN    - Notion integration token
  NOTION_PAGE_ID  - Parent Notion page ID

AWS credentials for Bedrock must be available via .env or ~/.aws/credentials.
"""

import argparse
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Load .env
# ---------------------------------------------------------------------------
_env_file = Path(__file__).parent / ".env"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            k, _, v = _line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

if not os.environ.get("AWS_DEFAULT_REGION"):
    os.environ["AWS_DEFAULT_REGION"] = os.environ.get("AWS_REGION", "us-east-1")

import briefing as br
import config as cfg
import notion as no
import youtube as yt

MIN_DURATION_SEC = 10 * 60  # skip videos shorter than 10 minutes

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("main")


def parse_args():
    p = argparse.ArgumentParser(description="YT Briefing local runner")
    p.add_argument("--video-url", help="Process a single video URL (skips RSS + duration filter)")
    p.add_argument("--since", help="Override last_run date (YYYY-MM-DD)")
    p.add_argument("--dry-run", action="store_true",
                   help="Print briefings to terminal instead of publishing to Notion")
    p.add_argument("--limit", type=int, default=3,
                   help="Max videos per channel (default: 3)")
    return p.parse_args()


def main():
    args = parse_args()
    run_start = datetime.now(timezone.utc)

    # ------------------------------------------------------------------
    # 1. Collect videos
    # ------------------------------------------------------------------
    videos: list[dict] = []

    if args.video_url:
        video = yt.fetch_video_from_url(args.video_url)
        if not video:
            sys.exit(f"Could not parse video ID from: {args.video_url}")
        videos.append(video)
        log.info("Single video: %s", video["title"])
    else:
        config = cfg.load_config()
        max_age_days = cfg.get_max_age_days(config)
        cutoff = run_start - timedelta(days=max_age_days)
        last_run = cfg.get_last_run(config)
        since = max(last_run, cutoff) if last_run else cutoff
        if args.since:
            since = _parse_since(args.since)
        log.info("Fetching videos since: %s", since.strftime("%Y-%m-%d %H:%M UTC"))

        for ch in cfg.get_active_channels(config):
            try:
                new = yt.fetch_new_videos(ch, since=since)[: args.limit]
                log.info("Channel '%s': %d new video(s)", ch["name"], len(new))
                videos.extend(new)
            except Exception as e:
                log.error("RSS fetch failed for '%s': %s", ch["name"], e)

        for url in cfg.get_one_off_urls(config):
            v = yt.fetch_video_from_url(url)
            if v:
                videos.append(v)
                log.info("One-off URL added: %s", url)

    if not videos:
        log.info("No new videos found.")
        return

    # ------------------------------------------------------------------
    # 2. Filter short videos (skip if < 10 minutes)
    #    One-off URLs bypass the filter so you can always force a video.
    # ------------------------------------------------------------------
    if not args.video_url:
        filtered = []
        for video in videos:
            duration = yt.fetch_video_duration_seconds(video["id"])
            if duration is None:
                log.warning("Duration unknown for '%s' — including anyway", video["title"])
                filtered.append(video)
            elif duration < MIN_DURATION_SEC:
                log.info("Skipping short video (%dm%ds): %s",
                         duration // 60, duration % 60, video["title"])
            else:
                log.info("  Duration %dm%ds — keeping: %s",
                         duration // 60, duration % 60, video["title"])
                filtered.append(video)
        videos = filtered

    if not videos:
        log.info("No videos remaining after duration filter.")
        _save_last_run(args, config, run_start)
        return

    # ------------------------------------------------------------------
    # 3. Fetch transcripts
    # ------------------------------------------------------------------
    for video in videos:
        log.info("Fetching transcript: %s", video["title"])
        video["transcript"] = yt.fetch_transcript(video["id"])
        log.info("  -> %d chars", len(video["transcript"]))

    # ------------------------------------------------------------------
    # 4. Generate briefings
    # ------------------------------------------------------------------
    briefings: list[str] = []
    for video in videos:
        log.info("Generating briefing: %s", video["title"])
        text = br.generate_briefing(video)
        briefings.append(text)
        log.info("  -> %d chars", len(text))

    # ------------------------------------------------------------------
    # 5a. Dry run — print to terminal
    # ------------------------------------------------------------------
    if args.dry_run:
        sep = "\n" + "=" * 72 + "\n"
        for video, briefing in zip(videos, briefings):
            print(sep)
            print(f"VIDEO: {video['title']}")
            print(f"URL:   {video['url']}")
            print()
            print(briefing)
        print(sep)
        log.info("Dry run complete — %d briefing(s) printed.", len(briefings))
        return

    # ------------------------------------------------------------------
    # 5b. Publish to Notion
    # ------------------------------------------------------------------
    notion_token = cfg.get_notion_token()
    notion_page_id = os.environ.get("NOTION_PAGE_ID", "")
    if not notion_page_id:
        sys.exit("ERROR: NOTION_PAGE_ID is not set. Add it to .env")

    log.info("Publishing to Notion...")
    page_url = no.publish_digest(
        videos=videos,
        briefings=briefings,
        notion_token=notion_token,
        parent_page_id=notion_page_id,
        run_date=run_start,
    )
    log.info("Notion page: %s", page_url)

    # ------------------------------------------------------------------
    # 6. Save last_run
    # ------------------------------------------------------------------
    _save_last_run(args, config, run_start)
    log.info("Done. %d video(s) processed.", len(videos))


def _save_last_run(args, config, run_start):
    if not args.video_url and not args.since:
        cfg.clear_one_off_urls(config)
        cfg.update_last_run(config, run_start)
        cfg.save_config(config)


def _parse_since(val: str) -> datetime:
    try:
        return datetime.strptime(val, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        sys.exit(f"Invalid --since date '{val}'. Use YYYY-MM-DD.")


if __name__ == "__main__":
    main()
