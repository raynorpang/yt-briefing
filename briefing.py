"""
Bedrock (Claude) integration — generate a structured briefing from a video transcript.

Authentication is via IAM — no API key required.

Environment variables (optional):
  BEDROCK_MODEL_ID  - Bedrock model ID (default: anthropic.claude-3-5-sonnet-20241022-v2:0)
  BEDROCK_REGION    - AWS region for Bedrock (default: us-east-1)
"""

import json
import os

import boto3

MODEL_ID = os.environ.get(
    "BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
)
BEDROCK_REGION = os.environ.get("BEDROCK_REGION", "us-east-1")
MAX_TRANSCRIPT_CHARS = 80_000  # ~60k tokens; trim to stay within context

SYSTEM_PROMPT = """
You are a research assistant that creates structured briefings from YouTube video transcripts.
The user follows technical and career-focused content and needs dense, actionable summaries.
Output must be clean Markdown. Be concise but complete. Never pad or repeat.
""".strip()

USER_PROMPT = """
Video: {title}
Channel: {channel}
Duration: {duration}
Transcript:
{transcript}

Generate a briefing with these exact sections:
1. TL;DR (3-5 sentences)
2. Key Concepts & Definitions (bullet list, term: definition format)
3. Timestamped Deep Dives (3-5 bullets, format: [MM:SS] Topic — why it matters)
4. Action Items (bullet list, omit section if none)
5. Executive Memo (2-3 paragraphs, prose)
""".strip()


def generate_briefing(video: dict) -> str:
    """
    Call Claude via Bedrock to generate a briefing for a video.
    Returns the briefing as a Markdown string.
    `video` must have keys: title, channel_name, duration, transcript
    """
    transcript = video.get("transcript", "")
    if not transcript:
        return "_No transcript available for this video._"

    if len(transcript) > MAX_TRANSCRIPT_CHARS:
        transcript = transcript[:MAX_TRANSCRIPT_CHARS] + "\n\n[transcript truncated]"

    prompt = USER_PROMPT.format(
        title=video["title"],
        channel=video["channel_name"],
        duration=video.get("duration") or "unknown",
        transcript=transcript,
    )

    client = boto3.client("bedrock-runtime", region_name=BEDROCK_REGION)
    response = client.invoke_model(
        modelId=MODEL_ID,
        body=json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 4096,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": prompt}],
        }),
        contentType="application/json",
        accept="application/json",
    )

    result = json.loads(response["body"].read())
    return result["content"][0]["text"]
