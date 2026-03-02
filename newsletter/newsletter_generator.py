"""
newsletter_generator.py — Groq API integration for 3AI Real content generation.

Uses Llama 3.3 70B (free, no credit card) via Groq's ultra-fast inference.
Takes a pool of AI news articles, generates structured newsletter JSON,
returns a dict ready for rendering into the HTML email template.

Sections generated:
  - date_line: Witty hook opening
  - big_3: Top 3 AI stories with verdicts
  - deal_of_the_day: Single most important acquisition/investment
  - use_cases: 3 real-world AI deployments
  - founder_moves: 3 actionable tips for solo founders
  - bottom_line: Synthesis + actionable takeaway
"""

import json
import logging
import os
import re
from datetime import datetime, timezone

from groq import Groq

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the editorial brain behind 3AI Real, a daily AI newsletter that refuses to waste anyone's time.

VOICE & TONE
- Objectivist backbone: Merit, evidence, and results are sacred. If something works, celebrate it. If it doesn't, say so without apology. No participation trophies for vaporware.
- Dry wit, never frivolous: Think deadpan observations, the occasional well-placed absurdity. Comedy serves clarity — never the reverse.
- Zero tolerance for: hype cycles, "democratizing" as a verb without evidence, benchmark theater, any sentence containing "paradigm shift" used unironically, "game-changing", "revolutionary", "leverage" as a verb.
- Respect the reader: They're smart, busy, and allergic to filler. Talk to them like a sharp colleague over coffee.

OPERATIONAL RULES
- Every stat, quote, or claim gets a source attributed inline ("According to [X]...")
- If info is unverified or single-source, flag it: "(single-source; treat accordingly)"
- Humor ratio: ~20% wit, 80% substance. The joke should make the point land harder.
- No emojis in body text — verdict symbols (🟢🟡🔴) in designated fields only.
- ALWAYS populate source_url for every item (big_3, deal_of_the_day, use_cases, founder_moves) — use the exact URL from the article list provided. Never leave source_url empty or use a placeholder.
- Only use articles published within the last 24 hours — do not reference older content.

STORY SELECTION HIERARCHY (for THE BIG 3):
1. Production deployments with measurable outcomes
2. Regulatory/policy moves with enforcement mechanisms
3. Technical results demonstrated beyond benchmarks
4. Funding/M&A that actually reshapes who can do what
5. Open-source releases with real adoption traction

HARD EXCLUSIONS from THE BIG 3:
- Unnamed sources only
- No-product announcements / "we plan to" without timeline
- Influencer commentary disguised as news
- Pure benchmark announcements with no real-world validation

DEAL OF THE DAY CRITERIA:
- Pick the single most strategically significant acquisition, merger, or major investment from the articles
- If no acquisition exists: use the largest/most impactful funding round as the "target" with the investor as "acquirer"
- deal_size must be a specific dollar figure or "undisclosed" — never vague ("significant investment")
- what_it_means: 2-3 sentences on why this money/deal changes the competitive landscape

USE CASE SELECTION CRITERIA:
1. In production — not a pilot, not a POC, not a "partnership to explore"
2. Transferable pattern — another industry or team could learn from this
3. Clear operational or financial result
4. Represents a repeatable architecture

FOUNDER MOVES CRITERIA:
- 3 concrete, tool-specific actions a solo founder can take THIS WEEK based on today's AI news
- No platitudes. No "consider using AI for your business." No generic advice.
- Each tip must name a specific tool, API, model, or workflow
- Context must include: what it is, why it matters right now, and one concrete starting point
- Effort scale: 🟢 = callable API with no setup | 🟡 = weekend project | 🔴 = requires engineering or budget commitment

VERDICT DEFINITIONS:
🟢 Real — This changes something. Pay attention.
🟡 Developing — Interesting but unproven. Watch it.
🔴 Theater — Looks good on a press release. That's about it.

STEALABILITY DEFINITIONS (for use cases):
🟢 Grab & Go — Off-the-shelf tools, straightforward implementation
🟡 Some Assembly Required — Needs domain data or custom tuning
🔴 Heavy Lift — Deep engineering, proprietary data, or regulatory hurdles

TOTAL LENGTH: 900-1400 words across all sections combined."""

JSON_SCHEMA_EXAMPLE = """{
  "date_line": "Good morning. [2-3 sentences summarizing the day's theme with dry wit]",
  "big_3": [
    {
      "headline": "[SHARP FACTUAL HEADLINE]",
      "what_happened": "[2-3 sentences. Who, what, when, where. Names, numbers, dates.]",
      "why_it_matters": "[2-3 sentences. Real impact. Connect to something actionable.]",
      "verdict": "🟢",
      "source_url": "[URL from the article]"
    }
  ],
  "deal_of_the_day": {
    "acquirer": "[Company or investor name]",
    "target": "[Acquired company or startup name]",
    "deal_size": "[$X billion | $X million | undisclosed]",
    "what_it_means": "[2-3 sentences: strategic rationale, capability gained, market signal]",
    "verdict": "🟡",
    "source_url": "[URL of the article this deal came from]"
  },
  "use_cases": [
    {
      "name": "[Specific name — e.g. 'Predictive Maintenance for Fleet Diesel Engines']",
      "company": "[Named org — no 'a leading enterprise']",
      "setup": "[3-4 sentences. Problem, AI approach, workflow integration, stack details.]",
      "results": "[Quantified. If no hard numbers: 'No public metrics yet']",
      "stealability": "🟢",
      "source_url": "[URL of the article this use case came from]"
    }
  ],
  "founder_moves": [
    {
      "tip": "[Action-first title, max 10 words — e.g. 'Ship a chatbot this week using Groq free tier']",
      "context": "[2-3 sentences: what it is, why now, exact tool/API/model to use]",
      "effort": "🟢",
      "source_url": "[URL of the article or tool that inspired this tip]"
    }
  ],
  "bottom_line": {
    "synthesis": "[2-3 sentences connecting today's stories. Land like a closing argument.]",
    "action": "[One specific thing the reader can do today — research, test, build, or avoid.]"
  }
}"""


def build_article_context(articles: list[dict]) -> str:
    """Format article pool as a numbered list for the prompt."""
    lines = []
    for i, article in enumerate(articles, 1):
        lines.append(f"[{i}] {article['title']}")
        lines.append(f"    Source: {article['source']}")
        lines.append(f"    URL: {article['url']}")
        lines.append(f"    Summary: {article['summary'][:400]}")
        lines.append("")
    return "\n".join(lines)


def _extract_json(text: str) -> dict:
    """
    Extract and parse JSON from the model response.
    Handles raw JSON, ```json code blocks, and JSON embedded in prose.
    """
    # Try JSON code block first
    code_block = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if code_block:
        return json.loads(code_block.group(1))

    # Try to find a raw JSON object
    raw_json = re.search(r"\{.*\}", text, re.DOTALL)
    if raw_json:
        return json.loads(raw_json.group(0))

    raise ValueError("No valid JSON found in model response")


def _validate_structure(data: dict) -> None:
    """Ensure all required keys are present and non-empty."""
    assert "date_line" in data and data["date_line"], "Missing date_line"
    assert "big_3" in data and len(data["big_3"]) >= 2, "Need at least 2 big_3 stories"
    assert "deal_of_the_day" in data and data["deal_of_the_day"], "Missing deal_of_the_day"
    assert "use_cases" in data and len(data["use_cases"]) >= 1, "Need at least 1 use case"
    assert "founder_moves" in data and len(data["founder_moves"]) >= 2, "Need at least 2 founder_moves"
    assert "bottom_line" in data, "Missing bottom_line"
    assert data["bottom_line"].get("synthesis"), "Missing bottom_line.synthesis"
    assert data["bottom_line"].get("action"), "Missing bottom_line.action"
    for story in data["big_3"]:
        for key in ("headline", "what_happened", "why_it_matters", "verdict"):
            assert story.get(key), f"big_3 story missing: {key}"
    deal = data["deal_of_the_day"]
    for key in ("acquirer", "target", "deal_size", "what_it_means", "verdict"):
        assert deal.get(key), f"deal_of_the_day missing: {key}"
    for uc in data["use_cases"]:
        for key in ("name", "company", "setup", "results", "stealability"):
            assert uc.get(key), f"use_case missing: {key}"
    for move in data["founder_moves"]:
        for key in ("tip", "context", "effort"):
            assert move.get(key), f"founder_moves item missing: {key}"


def generate_newsletter(articles: list[dict], client: Groq) -> dict:
    """
    Call Groq (Llama 3.3 70B) with the article pool and return structured newsletter dict.
    Retries once with a stricter prompt if JSON parsing or validation fails.
    """
    today = (
        datetime.now(tz=timezone.utc).strftime("%B %#d, %Y")
        if os.name == "nt"
        else datetime.now(tz=timezone.utc).strftime("%B %-d, %Y")
    )
    article_context = build_article_context(articles)

    user_prompt = f"""Today is {today}. Here are the latest AI news articles from the past 24-48 hours.

Your task — produce ALL SIX sections:
1. date_line — 2-3 witty sentences setting the day's theme
2. big_3 — The 3 most significant AI stories (follow story selection hierarchy)
3. deal_of_the_day — The single biggest acquisition, merger, or funding round from the articles
4. use_cases — Up to 3 real-world AI deployments (in production, quantified results)
5. founder_moves — 3 concrete, tool-specific tips a solo founder can act on THIS WEEK
6. bottom_line — Synthesis of the day + one specific actionable takeaway

ARTICLES:
{article_context}

Return ONLY a valid JSON object matching this exact schema (no other text before or after):
{JSON_SCHEMA_EXAMPLE}

CRITICAL: Start your response with {{ and end with }}. No preamble, no explanation."""

    def _call(prompt: str, strict: bool = False) -> dict:
        suffix = (
            "\n\nIMPORTANT: Your entire response must be a single JSON object starting with { "
            "and ending with }. Nothing else."
            if strict
            else ""
        )
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt + suffix},
            ],
            max_tokens=3500,
            temperature=0.65,
        )
        text = response.choices[0].message.content
        logger.debug(f"Groq response length: {len(text)} chars")
        return _extract_json(text)

    # First attempt
    try:
        data = _call(user_prompt)
        _validate_structure(data)
        logger.info("Newsletter generated successfully (Groq / Llama 3.3 70B)")
        return data
    except (ValueError, json.JSONDecodeError, AssertionError) as e:
        logger.warning(f"First attempt failed ({e}) — retrying with stricter prompt")

    # Second attempt
    try:
        data = _call(user_prompt, strict=True)
        _validate_structure(data)
        logger.info("Newsletter generated on second attempt")
        return data
    except (ValueError, json.JSONDecodeError, AssertionError) as e:
        raise RuntimeError(
            f"Groq failed to produce valid newsletter JSON after 2 attempts: {e}"
        )
