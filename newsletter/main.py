"""
main.py — Pipeline orchestrator for 3AI Real daily newsletter.

Usage:
  python newsletter/main.py                       # Normal send to all subscribers
  python newsletter/main.py --dry-run             # Full pipeline, no email sent
  python newsletter/main.py --test-email=a@b.com  # Send only to test address

GitHub Actions runs this script daily at 6 AM UTC via the cron workflow.
Exit code 1 = pipeline failure (triggers GitHub Actions failure notification).
"""

import argparse
import logging
import os
import sys
from pathlib import Path

# Allow running from project root or from newsletter/ directory
sys.path.insert(0, str(Path(__file__).parent.parent))

from groq import Groq
from dotenv import load_dotenv

from newsletter.email_sender import send_newsletter_batch
from newsletter.news_fetcher import build_article_pool
from newsletter.newsletter_generator import generate_newsletter
from newsletter.subscriber_manager import get_active_subscribers

# Load .env for local development (override=True forces values even if vars already exist as empty)
load_dotenv(override=True)


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


def load_env(test_mode: bool = False) -> dict:
    """
    Load and validate environment variables.
    In test_mode (--test-email), Supabase keys are optional — the subscriber
    list is bypassed and the unsubscribe URL falls back to a placeholder.
    """
    gmail_user = os.environ.get("GMAIL_USER", "")
    env = {
        "GROQ_API_KEY": os.environ.get("GROQ_API_KEY"),
        "GMAIL_USER": gmail_user,
        "GMAIL_APP_PASSWORD": os.environ.get("GMAIL_APP_PASSWORD"),
        "FROM_EMAIL": os.environ.get("FROM_EMAIL", f"3AI Real <{gmail_user}>"),
        "SUPABASE_URL": os.environ.get("SUPABASE_URL", ""),
        "SUPABASE_SERVICE_KEY": os.environ.get("SUPABASE_SERVICE_KEY", ""),
        "OWNER_EMAIL": os.environ.get("OWNER_EMAIL", ""),
    }

    # Always required
    always_required = ["GROQ_API_KEY", "GMAIL_USER", "GMAIL_APP_PASSWORD"]
    # Only required for full production runs
    prod_required = ["SUPABASE_URL", "SUPABASE_SERVICE_KEY"]

    missing = [k for k in always_required if not env[k]]
    if not test_mode:
        missing += [k for k in prod_required if not env[k]]

    if missing:
        raise ValueError(f"Missing required environment variables: {', '.join(missing)}")
    return env


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="3AI Real newsletter pipeline")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run full pipeline but skip actual email sending",
    )
    parser.add_argument(
        "--test-email",
        metavar="EMAIL",
        help="Send only to this address (ignores subscriber list, Supabase not required)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug-level logging",
    )
    return parser.parse_args()


def run_pipeline(dry_run: bool = False, test_email: str | None = None) -> None:
    logger = logging.getLogger("main")
    is_test = bool(test_email) or dry_run

    # 1. Validate environment
    env = load_env(test_mode=is_test)
    logger.info(f"Environment validated (test_mode={is_test})")

    # 2. Fetch subscribers — skipped entirely when --test-email is set
    subscribers = []
    if not test_email:
        subscribers = get_active_subscribers()
        if not subscribers and not dry_run:
            logger.info("No confirmed subscribers yet. Add subscribers via the GitHub Pages form.")
            return

    # Always prepend OWNER_EMAIL so the daily cron always reaches the account owner
    owner = env.get("OWNER_EMAIL", "")
    if owner and not any(s.get("email") == owner for s in subscribers):
        subscribers = [{"email": owner, "unsubscribe_token": "owner"}] + subscribers
        logger.info(f"Owner email prepended: {owner}")

    # 3. Fetch and score news articles
    logger.info("Fetching AI news from RSS feeds...")
    articles = build_article_pool()
    logger.info(f"Article pool: {len(articles)} articles ready")

    # 4. Generate newsletter content via Groq (Llama 3.3 70B — free tier)
    logger.info("Generating newsletter via Groq (Llama 3.3 70B)...")
    client = Groq(api_key=env["GROQ_API_KEY"])
    newsletter_data = generate_newsletter(articles, client)
    logger.info("Newsletter content generated")
    logger.info(f"Big 3: {[s['headline'][:55] for s in newsletter_data.get('big_3', [])]}")

    # 5. Send
    supabase_url = env["SUPABASE_URL"] or "https://your-project.supabase.co"
    logger.info(f"Sending (dry_run={dry_run}, test_email={test_email or 'all subscribers'})")
    result = send_newsletter_batch(
        subscribers=subscribers,
        data=newsletter_data,
        from_email=env["FROM_EMAIL"],
        supabase_url=supabase_url,
        dry_run=dry_run,
        test_email=test_email,
    )

    # 6. Summary
    if dry_run:
        logger.info("Dry run complete — no emails sent")
    else:
        sent = result.get("sent", 0)
        failed = result.get("failed", 0)
        logger.info(f"Pipeline complete — sent: {sent}, failed: {failed}")
        if failed > 0:
            logger.warning(f"{failed} emails failed to send")


def main() -> None:
    args = parse_args()
    setup_logging(verbose=args.verbose)
    logger = logging.getLogger("main")

    try:
        run_pipeline(dry_run=args.dry_run, test_email=args.test_email)
    except RuntimeError as e:
        logger.error(f"Pipeline error: {e}")
        sys.exit(1)
    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        sys.exit(1)
    except Exception as e:
        logger.exception(f"Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
