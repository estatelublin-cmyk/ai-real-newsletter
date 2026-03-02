"""
email_sender.py — Gmail SMTP email delivery for 3AI Real.

Renders the HTML template per-subscriber (unique unsubscribe token in footer),
then sends each email via Gmail SMTP using a Google App Password.
smtplib is Python built-in — no extra packages needed.

Sections rendered:
  - big_3: Numbered cards (01/02/03) with colored verdict left-border
  - deal_of_the_day: Spotlight block with giant deal size number
  - use_cases: Numbered cards with stealability badges
  - founder_moves: Arrow-led tips with inline effort badges
  - bottom_line: Full-width green CTA bar
"""

import logging
import os
import smtplib
import time
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

logger = logging.getLogger(__name__)

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
BATCH_SLEEP_SECONDS = 0.5

TEMPLATE_PATH = Path(__file__).parent.parent / "templates" / "email_template.html"

# Shared color/label maps
VERDICT_COLORS = {"🟢": "#00cc66", "🟡": "#ffcc00", "🔴": "#ff4444"}
VERDICT_LABELS = {"🟢": "REAL", "🟡": "DEVELOPING", "🔴": "THEATER"}
EFFORT_COLORS = {"🟢": "#00cc66", "🟡": "#ffcc00", "🔴": "#ff4444"}
EFFORT_LABELS = {"🟢": "TODAY", "🟡": "WEEKEND", "🔴": "COMMIT"}
STEAL_LABELS  = {"🟢": "GRAB &amp; GO", "🟡": "SOME ASSEMBLY", "🔴": "HEAVY LIFT"}


def _load_template() -> str:
    return TEMPLATE_PATH.read_text(encoding="utf-8")


def _escape(text: str) -> str:
    """Minimal HTML escaping for injected text."""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _verdict_badge(icon: str, label_map: dict, color_map: dict) -> str:
    color = color_map.get(icon, "#ffcc00")
    label = label_map.get(icon, "")
    return (
        f'<table cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td style="background:{color}18; border:1px solid {color}55; border-radius:4px; padding:4px 12px;">'
        f'<span style="font-size:11px; color:{color}; font-weight:700; letter-spacing:1px;">'
        f'{icon} {label}'
        f'</span></td></tr></table>'
    )


# ─────────────────────────────────────────────
#  SECTION RENDERERS
# ─────────────────────────────────────────────

def _render_big_3(stories: list[dict]) -> str:
    out = ""
    for i, story in enumerate(stories, 1):
        v = story.get("verdict", "🟡")
        color = VERDICT_COLORS.get(v, "#ffcc00")
        num = f"0{i}" if i < 10 else str(i)
        url = story.get("source_url", "#")
        out += f"""
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
               style="margin-bottom:28px; border-left:4px solid {color};">
          <tr>
            <td width="40" valign="top" style="padding:0 12px 0 14px;">
              <span style="font-size:28px; font-weight:900; color:{color}; opacity:0.55; line-height:1;
                           font-family:Georgia,'Times New Roman',serif;">{num}</span>
            </td>
            <td valign="top">
              <h3 style="margin:0 0 10px; font-size:17px; font-weight:700; color:#ffffff; line-height:1.35;">
                <a href="{url}" style="color:#ffffff; text-decoration:none;">{_escape(story.get('headline',''))}</a>
              </h3>
              <p style="margin:0 0 7px; font-size:13px; color:#888888; line-height:1.65;">
                <strong style="color:#bbbbbb;">What happened:</strong>&nbsp;{_escape(story.get('what_happened',''))}
              </p>
              <p style="margin:0 0 14px; font-size:13px; color:#888888; line-height:1.65;">
                <strong style="color:#bbbbbb;">Why it matters:</strong>&nbsp;{_escape(story.get('why_it_matters',''))}
              </p>
              {_verdict_badge(v, VERDICT_LABELS, VERDICT_COLORS)}
            </td>
          </tr>
        </table>"""
    return out


def _render_deal(deal: dict) -> str:
    if not deal:
        return ""
    v = deal.get("verdict", "🟡")
    color = VERDICT_COLORS.get(v, "#ffcc00")
    label = VERDICT_LABELS.get(v, "DEVELOPING")
    acquirer = _escape(deal.get("acquirer", ""))
    target   = _escape(deal.get("target", ""))
    size     = _escape(deal.get("deal_size", "undisclosed"))
    meaning  = _escape(deal.get("what_it_means", ""))
    return f"""
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
           style="margin-bottom:24px; background:#161616; border-radius:4px; border:1px solid #1e1e1e;">
      <tr>
        <td style="padding:22px 26px;">
          <p style="margin:0 0 8px; font-size:11px; color:#555555; text-transform:uppercase;
                    letter-spacing:2px; font-weight:600;">
            {acquirer} &rarr; {target}
          </p>
          <p style="margin:0 0 14px; font-size:44px; font-weight:900; color:#ff9500; line-height:1;
                    letter-spacing:-2px; font-family:Georgia,'Times New Roman',serif;">
            {size}
          </p>
          <p style="margin:0 0 18px; font-size:14px; color:#aaaaaa; line-height:1.7;">
            {meaning}
          </p>
          {_verdict_badge(v, VERDICT_LABELS, VERDICT_COLORS)}
          <p style="margin:10px 0 0; font-size:12px;">
            <a href="{deal.get('source_url','#')}" style="color:#555555; text-decoration:underline;">Read source &rarr;</a>
          </p>
        </td>
      </tr>
    </table>"""


def _render_use_cases(use_cases: list[dict]) -> str:
    out = ""
    for i, uc in enumerate(use_cases, 1):
        s = uc.get("stealability", "🟡")
        color = VERDICT_COLORS.get(s, "#ffcc00")
        label = STEAL_LABELS.get(s, "SOME ASSEMBLY")
        num = f"0{i}" if i < 10 else str(i)
        out += f"""
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
               style="margin-bottom:24px; border-left:2px solid #282828;">
          <tr>
            <td style="padding-left:18px;">
              <p style="margin:0 0 5px; font-size:10px; color:#444444; text-transform:uppercase;
                        letter-spacing:2px; font-weight:600;">
                USE CASE {num} &bull; {_escape(uc.get('company',''))}
              </p>
              <h3 style="margin:0 0 9px; font-size:16px; font-weight:700; color:#ffffff; line-height:1.35;">
                {_escape(uc.get('name',''))}
              </h3>
              <p style="margin:0 0 7px; font-size:13px; color:#888888; line-height:1.65;">
                {_escape(uc.get('setup',''))}
              </p>
              <p style="margin:0 0 14px; font-size:13px; color:#888888; line-height:1.65;">
                <strong style="color:#bbbbbb;">Results:</strong>&nbsp;{_escape(uc.get('results',''))}
              </p>
              <table cellpadding="0" cellspacing="0" border="0" style="margin-bottom:8px;">
                <tr>
                  <td style="background:{color}18; border:1px solid {color}55; border-radius:4px; padding:4px 12px;">
                    <span style="font-size:11px; color:{color}; font-weight:700; letter-spacing:1px;">
                      {s} STEAL-ABILITY: {label}
                    </span>
                  </td>
                </tr>
              </table>
              <p style="margin:0; font-size:12px;">
                <a href="{uc.get('source_url','#')}" style="color:#555555; text-decoration:underline;">Read source &rarr;</a>
              </p>
            </td>
          </tr>
        </table>"""
    return out


def _render_founder_moves(moves: list[dict]) -> str:
    out = ""
    for move in moves:
        effort = move.get("effort", "🟡")
        ec = EFFORT_COLORS.get(effort, "#ffcc00")
        el = EFFORT_LABELS.get(effort, "WEEKEND")
        tip     = _escape(move.get("tip", ""))
        context = _escape(move.get("context", ""))
        out += f"""
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
               style="margin-bottom:22px;">
          <tr>
            <td width="20" valign="top" style="padding-top:3px; color:#a78bfa; font-size:18px;
                                               font-weight:700; line-height:1;">&#8594;</td>
            <td valign="top">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
                     style="margin-bottom:6px;">
                <tr>
                  <td valign="middle">
                    <span style="font-size:15px; font-weight:700; color:#ffffff;">{tip}</span>
                  </td>
                  <td align="right" valign="middle" style="white-space:nowrap; padding-left:10px;">
                    <span style="font-size:10px; color:{ec}; font-weight:700;
                                 background:{ec}18; border:1px solid {ec}55;
                                 border-radius:3px; padding:3px 9px; letter-spacing:1px;">
                      {effort} {el}
                    </span>
                  </td>
                </tr>
              </table>
              <p style="margin:0 0 6px; font-size:13px; color:#888888; line-height:1.65;">{context}</p>
              <a href="{move.get('source_url','#')}" style="font-size:12px; color:#555555; text-decoration:underline;">Read source &rarr;</a>
            </td>
          </tr>
        </table>"""
    return out


# ─────────────────────────────────────────────
#  MAIN RENDER
# ─────────────────────────────────────────────

def render_email(template_html: str, data: dict, unsubscribe_url: str, date_str: str) -> str:
    """Inject all newsletter data into the HTML template."""
    html = template_html

    html = html.replace("{{date}}", date_str)
    html = html.replace("{{date_line}}", _escape(data.get("date_line", "")))

    html = html.replace("{{big_3_content}}",       _render_big_3(data.get("big_3", [])))
    html = html.replace("{{deal_content}}",         _render_deal(data.get("deal_of_the_day", {})))
    html = html.replace("{{use_cases_content}}",    _render_use_cases(data.get("use_cases", [])))
    html = html.replace("{{founder_moves_content}}", _render_founder_moves(data.get("founder_moves", [])))

    bottom = data.get("bottom_line", {})
    html = html.replace("{{bottom_line_synthesis}}", _escape(bottom.get("synthesis", "")))
    html = html.replace("{{bottom_line_action}}",    _escape(bottom.get("action", "")))

    html = html.replace("{{unsubscribe_token}}", unsubscribe_url)
    return html


def _build_subject(data: dict, date_str: str) -> str:
    headlines = data.get("big_3", [])
    if headlines:
        return f"3AI Real | {date_str}: {headlines[0].get('headline','')[:55]}"
    return f"3AI Real — {date_str}"


# ─────────────────────────────────────────────
#  SEND
# ─────────────────────────────────────────────

def send_newsletter_batch(
    subscribers: list[dict],
    data: dict,
    from_email: str,
    supabase_url: str,
    dry_run: bool = False,
    test_email: str | None = None,
) -> dict:
    """
    Send the newsletter to all subscribers via Gmail SMTP.

    Args:
        subscribers: List of {"email": str, "unsubscribe_token": str}
        data: Structured newsletter dict from newsletter_generator
        from_email: Display sender (e.g., "3AI Real <estatelublin@gmail.com>")
        supabase_url: Base Supabase URL for unsubscribe links
        dry_run: If True, skip actual sending and print first email to stdout
        test_email: Comma-separated emails to override subscriber list

    Returns:
        {"sent": int, "failed": int}
    """
    gmail_user = os.environ["GMAIL_USER"]
    gmail_app_password = os.environ["GMAIL_APP_PASSWORD"]

    template_html = _load_template()
    date_str = (
        datetime.now(tz=timezone.utc).strftime("%B %#d, %Y")
        if os.name == "nt"
        else datetime.now(tz=timezone.utc).strftime("%B %-d, %Y")
    )
    subject = _build_subject(data, date_str)
    unsub_base = f"{supabase_url}/functions/v1/unsubscribe"

    # Override subscriber list for test mode
    if test_email:
        test_emails = [e.strip() for e in test_email.split(",")]
        subscribers = [{"email": e, "unsubscribe_token": "test-token"} for e in test_emails]
        logger.info(f"TEST MODE: sending only to {test_emails}")

    if not subscribers:
        logger.info("No subscribers — nothing to send")
        return {"sent": 0, "failed": 0}

    if dry_run:
        sub = subscribers[0]
        url = f"{unsub_base}?token={sub.get('unsubscribe_token','')}"
        html = render_email(template_html, data, url, date_str)
        logger.info(f"DRY RUN — would send {len(subscribers)} emails | Subject: {subject}")
        print(html[:3000])
        return {"sent": 0, "failed": 0, "dry_run": True}

    sent = 0
    failed = 0

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(gmail_user, gmail_app_password)
            logger.info(f"Gmail SMTP connected as {gmail_user}")

            for i, sub in enumerate(subscribers):
                try:
                    url = f"{unsub_base}?token={sub.get('unsubscribe_token','')}"
                    html = render_email(template_html, data, url, date_str)

                    msg = MIMEMultipart("alternative")
                    msg["Subject"] = subject
                    msg["From"] = from_email
                    msg["To"] = sub["email"]
                    msg.attach(MIMEText(html, "html", "utf-8"))

                    server.sendmail(gmail_user, sub["email"], msg.as_string())
                    sent += 1
                    logger.info(f"  [{i+1}/{len(subscribers)}] OK {sub['email']}")

                    if i < len(subscribers) - 1:
                        time.sleep(BATCH_SLEEP_SECONDS)

                except Exception as e:
                    failed += 1
                    logger.error(f"  [{i+1}/{len(subscribers)}] ✗ {sub['email']}: {e}")

    except smtplib.SMTPAuthenticationError:
        logger.error("Gmail SMTP auth failed — check GMAIL_USER and GMAIL_APP_PASSWORD")
        logger.error("Generate an App Password at: https://myaccount.google.com/apppasswords")
        return {"sent": 0, "failed": len(subscribers)}
    except Exception as e:
        logger.error(f"SMTP connection error: {e}")
        return {"sent": sent, "failed": failed + (len(subscribers) - sent - failed)}

    logger.info(f"Send complete — sent: {sent}, failed: {failed}")
    return {"sent": sent, "failed": failed}
