# Claude Code Slack Bot (Python + E2B)

Mention the bot in Slack (`@random-number-bot write a haiku about dice`) and it runs your message
as a prompt to [Claude Code](https://e2b.dev/docs/template/examples/claude-code) inside a fresh
E2B sandbox, then replies in the thread with the result. The bot is `api/slack/events.py`.

- **Threads:** reply in a thread the bot has posted in (no re-mention needed) and it continues the
  conversation. Each sandbox is thrown away after the run, so the bot replays the thread
  transcript (`conversations.replies`) into the prompt each turn; no database needed.
- **Attachments:** images/files attached to a message are downloaded into the sandbox
  (`/tmp/inputs/`) so Claude can read them.
- **Sending files:** anything Claude writes to `/tmp/outputs/` is uploaded to the thread.
- **Reactions:** 👀 when a message is picked up, then ✅ on success or ❌ on failure.

## One-time E2B setup

1. Get an E2B API key from https://e2b.dev/dashboard.
2. Run `claude setup-token` locally (requires a Claude subscription) and copy the long-lived
   OAuth token. The bot passes it to Claude Code in the sandbox as `CLAUDE_CODE_OAUTH_TOKEN`.
3. Build the `claude-code` template:
   ```sh
   pip install e2b
   cd sandbox_template && E2B_API_KEY=... python build.py
   ```

## Setup

1. **Create a Slack app** at https://api.slack.com/apps → *From scratch*.
2. **OAuth & Permissions** → add Bot Token Scopes: `app_mentions:read`, `chat:write`, `channels:history`, `groups:history`, `files:read`, `files:write`, `reactions:write` (or paste `slack-manifest.yml` into the App Manifest editor). Install to workspace and copy the **Bot User OAuth Token** (`xoxb-...`). After changing scopes or events, **reinstall** the app.
3. **Basic Information** → copy the **Signing Secret**.
4. **Deploy to Vercel** and set env vars:
   ```sh
   vercel link
   vercel env add SLACK_SIGNING_SECRET production
   vercel env add SLACK_BOT_TOKEN production
   vercel env add E2B_API_KEY production
   vercel env add CLAUDE_CODE_OAUTH_TOKEN production
   vercel --prod
   ```
5. **Event Subscriptions** → enable, set Request URL to
   `https://<your-project>.vercel.app/api/slack/events`, and subscribe to the bot events `app_mention`, `message.channels`, `message.groups`. Save (reinstall if prompted).
6. Invite the bot to a channel (`/invite @yourbot`) and mention it.

> Note: Vercel Deployment Protection must not block `/api/slack/events` on the production URL, or Slack can't reach it.

> Note: Claude usually takes longer than Slack's 3-second ack window. The bot posts "⏳ Working on it…",
> keeps running (up to ~4 minutes), then edits that message with the answer. Slack's automatic retries
> are acknowledged and ignored, so you get one reply per mention.
