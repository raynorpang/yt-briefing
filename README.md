# YT Briefing

A local Python script that monitors YouTube channels via RSS, fetches transcripts, generates AI-powered briefings using Claude (via AWS Bedrock), and publishes a structured digest page to Notion.

Run it manually or drop it in a cron job.

---

## How it works

```
config/channels.json  (channel list + last_run timestamp)
         │
         ▼
   YouTube RSS feeds  →  new videos since last run
         │
         ▼
  youtube-transcript-api  →  transcript per video
         │
         ▼
   AWS Bedrock (Claude)  →  structured briefing per video
         │
         ▼
      Notion API  →  daily digest page
```

Videos shorter than 10 minutes are skipped automatically. The `last_run` timestamp in `channels.json` is updated after each successful run so the next run picks up where it left off.

> **Note on cloud IPs**: YouTube blocks transcript fetches from AWS/GCP/Azure IPs. This script must run locally (residential IP).

---

## Prerequisites

- Python 3.12+
- AWS account with Bedrock access (Claude models enabled in your region)
- Notion account + integration token

---

## Setup

### 1. Clone and install dependencies

```bash
git clone https://github.com/yourname/yt-briefing.git
cd yt-briefing
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

| Variable | Description |
|----------|-------------|
| `NOTION_TOKEN` | Notion integration token (from [notion.so/my-integrations](https://www.notion.so/my-integrations)) |
| `NOTION_PAGE_ID` | Parent Notion page ID or full URL |
| `BEDROCK_MODEL_ID` | Bedrock model (default: `us.anthropic.claude-sonnet-4-5-20250929-v1:0`) |
| `BEDROCK_REGION` | AWS region with Bedrock enabled (default: `us-east-1`) |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | AWS credentials, or use `AWS_PROFILE` / `~/.aws/credentials` |

### 3. Set up Notion

1. Go to [notion.so/my-integrations](https://www.notion.so/my-integrations) → create an integration
2. Copy the integration token → set as `NOTION_TOKEN` in `.env`
3. Create a Notion page to hold daily digests (e.g. "YouTube Briefings")
4. Share that page with your integration: open the page → `...` menu → **Connections** → add your integration
5. Copy the page ID from the URL → set as `NOTION_PAGE_ID` in `.env`

### 4. Enable Bedrock model access

In the AWS Console → Bedrock → Model access → request access for `Claude Sonnet` (cross-region inference profile). The default model ID uses the `us.` prefix for cross-region inference.

### 5. Configure channels

Edit `config/channels.json` to add the YouTube channels you want to follow:

```json
{
  "channels": [
    {
      "id": "UCxxxxxxxxxxxxxxxxxxxxxx",
      "name": "Channel Display Name",
      "active": true
    }
  ],
  "one_off_urls": [],
  "last_run": null
}
```

To find a channel ID: go to the channel page → About → the URL contains `/channel/UCxxxxxx`.

Set `"active": false` to pause a channel without deleting it.

---

## Usage

```bash
# Process all new videos since last run
python3 main.py

# Override the since-date
python3 main.py --since 2026-05-01

# Process a single specific video (skips RSS + duration filter)
python3 main.py --video-url "https://www.youtube.com/watch?v=..."

# Dry run — print briefings to terminal, skip Notion
python3 main.py --dry-run

# Limit videos per channel (default: 3)
python3 main.py --limit 5
```

---

## Briefing format

Each video appears as a collapsible toggle in Notion:

```
## {Video Title}
Channel: {name} | Published: {date} | {URL}

### TL;DR
3–5 sentence summary.

### Key Concepts & Definitions
- Term: definition

### Timestamped Deep Dives
- [MM:SS] Topic — why it matters

### Action Items
- Concrete next steps

### Executive Memo
2–3 paragraph prose summary.
```

---

## File structure

```
yt-briefing/
├── main.py            # Entry point
├── youtube.py         # RSS feed + transcript + duration helpers
├── briefing.py        # Bedrock (Claude) briefing generation
├── notion.py          # Notion page builder
├── config.py          # Local config (reads/writes config/channels.json)
├── requirements.txt
├── .env.example       # Copy to .env and fill in
└── config/
    └── channels.json  # Channel list + last_run timestamp
```

---

## Scheduling (optional)

To run automatically, add a cron job:

```bash
# Edit crontab
crontab -e

# Run at 7am daily (adjust path and time as needed)
0 7 * * * cd /path/to/yt-briefing && /path/to/.venv/bin/python3 main.py >> /tmp/yt-briefing.log 2>&1
```
