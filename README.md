# 3AI Real — Automated Newsletter System

> The AI news you need. Minus the BS you don't.

Fully automated daily AI newsletter. Claude fetches real news, writes the content, and Resend delivers it. GitHub Actions runs everything. Zero manual effort after setup.

---

## Architecture

```
GitHub Actions (cron: 6 AM UTC daily)
    |
    └─ newsletter/main.py
         ├─ news_fetcher.py      → 6 RSS feeds → scored article pool
         ├─ newsletter_generator.py → Claude API → structured newsletter
         ├─ email_sender.py      → Resend → batch send to subscribers
         └─ subscriber_manager.py → Supabase (subscriber database)

GitHub Pages (docs/)             → Static subscription landing page
Supabase Edge Function           → Unsubscribe handler
```

---

## Prerequisites

- Python 3.12+
- GitHub account (for Actions + Pages)
- [Resend](https://resend.com) account (free tier: 3,000 emails/month)
- [Supabase](https://supabase.com) account (free tier)
- [Anthropic](https://console.anthropic.com) API key

---

## Setup Guide

### Step 1 — Supabase: Create subscriber table

In your Supabase project's **SQL Editor**, run:

```sql
CREATE TABLE subscribers (
  id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
  email text UNIQUE NOT NULL,
  subscribed_at timestamptz DEFAULT now(),
  confirmed boolean DEFAULT true,
  unsubscribe_token uuid DEFAULT gen_random_uuid()
);

ALTER TABLE subscribers ENABLE ROW LEVEL SECURITY;

-- Anonymous users (subscription form) can INSERT
CREATE POLICY "allow_insert" ON subscribers
  FOR INSERT TO anon WITH CHECK (true);

-- Service role (Python script) can SELECT
CREATE POLICY "allow_service_select" ON subscribers
  FOR SELECT TO service_role USING (true);
```

Note your **Project URL**, **anon key**, and **service role key** from Project Settings → API.

### Step 2 — Supabase Edge Function: Deploy unsubscribe handler

```bash
# Install Supabase CLI if you haven't
npm install -g supabase

# Link to your project
supabase login
supabase link --project-ref YOUR_PROJECT_ID

# Deploy the function
supabase functions deploy unsubscribe
```

### Step 3 — Resend: Configure sending domain

1. Go to [resend.com](https://resend.com) → Domains → Add Domain
2. Add your DNS records (SPF, DKIM, DMARC)
3. Create an API key with **Send** permission only
4. **For MVP testing**: You can skip domain verification and use `onboarding@resend.dev` as `FROM_EMAIL`

### Step 4 — Update docs/index.html with your Supabase credentials

In `docs/index.html`, find and replace:

```javascript
const SUPABASE_URL = 'https://YOUR_PROJECT_ID.supabase.co';
const SUPABASE_ANON_KEY = 'YOUR_ANON_KEY_HERE';
```

The **anon key is safe to expose** — Supabase RLS enforces INSERT-only access on the server side.

Also update the unsubscribe link in `supabase/functions/unsubscribe/index.ts`:
```typescript
<a href="https://your-github-pages-url">← Back to 3AI Real</a>
```

### Step 5 — GitHub: Create repository and add secrets

1. Push this project to a new GitHub repository
2. Go to **Settings → Secrets and variables → Actions → New repository secret**

| Secret Name | Value |
|-------------|-------|
| `ANTHROPIC_API_KEY` | Your Anthropic API key (`sk-ant-...`) |
| `RESEND_API_KEY` | Your Resend API key (`re_...`) |
| `FROM_EMAIL` | `3AI Real <newsletter@yourdomain.com>` |
| `SUPABASE_URL` | `https://xxxx.supabase.co` (include `https://`) |
| `SUPABASE_SERVICE_KEY` | Service role key from Supabase Project Settings |

### Step 6 — GitHub Pages: Enable subscription form

1. Go to **Settings → Pages**
2. Source: **Deploy from a branch**
3. Branch: `main` | Folder: `/docs`
4. Save. Your form will be live at `https://yourusername.github.io/your-repo-name/`

### Step 7 — Test the pipeline

#### Test locally:

```bash
# Clone the repo
pip install -r requirements.txt

# Copy env template and fill in your values
cp .env.example .env
# Edit .env with real keys

# Dry run (full pipeline, no emails sent)
python newsletter/main.py --dry-run

# Send to yourself only
python newsletter/main.py --test-email=your@email.com
```

#### Test on GitHub Actions:

1. Go to **Actions → Daily 3AI Real Newsletter**
2. Click **Run workflow**
3. Set **Dry run: true** for a safe first test
4. Check the logs for each pipeline step

### Step 8 — Go live

After your manual test succeeds, the cron job runs automatically every day at **6:00 AM UTC**.

---

## Local Development

```bash
# Install dependencies
pip install -r requirements.txt

# Full dry run
python newsletter/main.py --dry-run --verbose

# Test a single module
python -c "
from newsletter.news_fetcher import build_article_pool
import json
articles = build_article_pool()
print(f'Fetched {len(articles)} articles')
print(json.dumps(articles[0], indent=2))
"

# Test Supabase connection (requires .env)
python -c "
from dotenv import load_dotenv; load_dotenv()
from newsletter.subscriber_manager import get_subscriber_count
print(f'Subscribers: {get_subscriber_count()}')
"
```

---

## File Structure

```
.
├── .github/workflows/
│   └── daily_newsletter.yml    # GitHub Actions cron job
├── docs/                       # GitHub Pages subscription form
│   ├── index.html
│   └── styles.css
├── newsletter/                 # Core pipeline
│   ├── main.py                 # Orchestrator (entry point)
│   ├── news_fetcher.py         # RSS aggregation
│   ├── newsletter_generator.py # Claude API content generation
│   ├── email_sender.py         # Resend batch delivery
│   └── subscriber_manager.py   # Supabase CRUD
├── supabase/functions/
│   └── unsubscribe/index.ts   # Edge Function for unsubscribe
├── templates/
│   └── email_template.html    # HTML email template
├── .env.example               # Environment variable template
├── requirements.txt
└── README.md
```

---

## Cost (at 100 subscribers)

| Service | Monthly Cost |
|---------|-------------|
| Claude API | ~$1 |
| Resend | Free (3,000 emails/month) |
| Supabase | Free tier |
| GitHub Actions | Free tier |
| **Total** | **~$1/month** |

---

## Troubleshooting

**"No articles found"** — Check if the RSS feeds are accessible. Run `news_fetcher.py` locally with `--verbose` to see which feeds fail.

**"Claude returned invalid JSON"** — Usually a timeout or API issue. The pipeline retries once automatically. Check Actions logs for the raw response.

**"0 subscribers"** — Verify the Supabase RLS policy allows INSERT from anon, and your `docs/index.html` has the correct `SUPABASE_URL` and `SUPABASE_ANON_KEY`.

**Emails not delivered** — Check Resend dashboard for bounce/delivery logs. Verify your domain's DNS records (SPF, DKIM, DMARC) are correctly configured.

**GitHub Actions not triggering** — Cron jobs require at least one commit in the past 60 days, and GitHub occasionally delays cron runs by 15-20 minutes. Use `workflow_dispatch` to test manually.
