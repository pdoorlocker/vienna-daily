# 30-Day Low-Effort Launch Kit

Everything in the repo is wired so you can flip on email collection and a daily Telegram digest whenever you're ready.

## 1. Turn on the live email signup form (5 min)
Create a free account on **Buttondown**, **Beehiiv**, or **Formspree** and grab your form's `POST` URL. Then set it as a GitHub Actions variable:

```bash
gh variable set SIGNUP_ACTION --body "https://your-form-endpoint-here"
```

On the next build, the signup strip at the top of `index.html` and `archive/` automatically switches from "coming soon" to a working email signup form.

## 2. Optional: Turn on daily Telegram channel posts (5 min)
1. Message `@BotFather` in Telegram → `/newbot` → copy the bot token.
2. Create a public Telegram channel (e.g. `@viennadailybriefing`) and add your bot as an admin with permission to post messages.
3. Add two GitHub Actions secrets:

```bash
gh secret set TELEGRAM_BOT_TOKEN --body "YOUR_BOT_TOKEN"
gh secret set TELEGRAM_CHAT_ID --body "@your_channel_handle"
```

The workflow will automatically post a 3-bullet summary + link after each morning rebuild.

## 3. Ready-to-copy outreach templates

### Community post (r/wien / Vienna expat Facebook groups)
> Quick Vienna & Austria roundup for Sunday (Dec 20):
> - Federal Council gave final approval to the ÖBB restructuring (~€80M/yr expected savings) and capped the Climate Ticket hike (~€22 less than projected).
> - Reminder for drivers: 2027 digital-only motorway vignette is €106.80 if bought by Dec 31 (rising to €108.90 on Jan 1).
> - Wiener Linien unveiled its 2027 track/lift upgrade roadmap; today is also the last day for the Remise tram Advent market and Rathaus Advent Singing (free).
>
> I put together a clean, free 2-minute daily briefing for expats (no ads, no paywall, archive saved daily): https://pdoorlocker.github.io/vienna-daily/

### Organizer DM / tag template
> Hi! Just wanted to share that we featured [Event Name] in today's free Vienna & Austria Daily Briefing for English-speaking locals and expats: https://pdoorlocker.github.io/vienna-daily/ — thanks for putting it on!

## 4. Day-30 check-in
Skip vanity pageviews. Check **email subscribers** + **Telegram channel members**. If you pass 100–250 engaged subscribers organically with light weekly posting, automate the daily email send and pitch your first local sponsor (German school, tax advisor, relocation service, or clinic).
