# Launch & Automation Guide (Brevo + GitHub Actions)

Your daily briefing builds automatically from your published Google Doc, deploys to GitHub Pages, and emails your subscriber list via **Brevo Free** (300 emails/day, up to 100,000 contacts, $0/mo) with zero manual daily work.

## 1. Set up Brevo (5–10 min)
1. Create a free account at [brevo.com](https://www.brevo.com/).
2. **Verify your sender:** Go to **Settings → Senders, Domains & Dedicated IPs → Senders** and verify the email address you want to send from.
3. **Create a subscriber list:** Go to **Contacts → Lists** → create a list (e.g. `Vienna Daily Briefing`) and note its numeric **List ID** (shown next to the list name, e.g. `#2`).
4. **Create a signup form:** Go to **Contacts → Forms → Subscription** → build a simple email-only form connected to that list → copy the hosted form URL (`https://...sibforms.com/...`).
5. **Create an API key:** Go to **Settings → SMTP & API → API Keys → Generate a new API key** and copy it.

## 2. Add GitHub Actions secret & variables
In your repo (**Settings → Secrets and variables → Actions**), or via `gh` CLI:

```bash
# Secret (keep private)
gh secret set BREVO_API_KEY --body "xkeysib-..."

# Variables
gh variable set BREVO_LIST_ID --body "2"
gh variable set BREVO_SENDER_EMAIL --body "you@yourdomain.com"
gh variable set BREVO_SENDER_NAME --body "Vienna & Austria Daily Briefing"
gh variable set SIGNUP_ACTION --body "https://your-brevo-sibforms-url"
```

## 3. Test before going live
1. Go to **Actions → Update Vienna Daily Briefing → Run workflow**.
2. Leave `send_email` unchecked and enter your own address in **`test_email`**.
3. Confirm the formatted editorial briefing lands cleanly in your inbox.

**Safety guardrails built in:**
- `git push` commits **never** send emails — only the daily `02:00 UTC` schedule (or a manual `workflow_dispatch` with `send_email` checked) sends to your list.
- If `BREVO_API_KEY` or `BREVO_SENDER_EMAIL` is not set yet, the email step skips cleanly without failing the build.

## 4. Local dry-run preview
```bash
python3 scripts/send_email.py --dry-run --out /tmp/briefing-email.html
open /tmp/briefing-email.html
```

## 5. Ready-to-copy outreach templates

### Community post (r/wien / Vienna expat Facebook groups)
> Quick Vienna & Austria roundup for today:
> - [Top national story + figure]
> - [Top Vienna transit / municipal update]
> - [Top free/budget English-friendly event]
>
> I put together a clean, free 2-minute daily briefing for expats (no ads, no paywall, archive saved daily): https://pdoorlocker.github.io/vienna-daily/

### Organizer DM / tag template
> Hi! Just wanted to share that we featured [Event Name] in today's free Vienna & Austria Daily Briefing for English-speaking locals and expats: https://pdoorlocker.github.io/vienna-daily/ — thanks for putting it on!
