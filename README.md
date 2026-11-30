# Random Number Slack Bot (Python)

Mention the bot in Slack (`@bot`) and it replies in the thread with a random number (1–100).
The whole bot is `api/slack/events.py`, using only Python's standard library.

## Setup

1. **Create a Slack app** at https://api.slack.com/apps → *From scratch*.
2. **OAuth & Permissions** → add Bot Token Scopes: `app_mentions:read`, `chat:write`. Install to workspace and copy the **Bot User OAuth Token** (`xoxb-...`).
3. **Basic Information** → copy the **Signing Secret**.
4. **Deploy to Vercel** and set env vars:
   ```sh
   vercel link
   vercel env add SLACK_SIGNING_SECRET production
   vercel env add SLACK_BOT_TOKEN production
   vercel --prod
   ```
5. **Event Subscriptions** → enable, set Request URL to
   `https://<your-project>.vercel.app/api/slack/events`, and subscribe to the bot event `app_mention`. Save (reinstall if prompted).
6. Invite the bot to a channel (`/invite @yourbot`) and mention it.

> Note: Vercel Deployment Protection must not block `/api/slack/events` on the production URL, or Slack can't reach it.
