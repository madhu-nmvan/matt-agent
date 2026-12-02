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
- **GitHub (optional):** with a GitHub App configured, Claude can clone, branch, commit, push and
  open PRs using a token minted fresh for each request that expires after 1 hour. See
  [GitHub access](#optional-github-access).

## One-time E2B setup

1. Get an E2B API key from https://e2b.dev/dashboard.
2. Run `claude setup-token` locally (requires a Claude subscription) and copy the long-lived
   OAuth token. The bot passes it to Claude Code in the sandbox as `CLAUDE_CODE_OAUTH_TOKEN`.
3. Build the `claude-code` template (it includes `git` and the GitHub CLI `gh`):
   ```sh
   pip install e2b
   cd sandbox_template && E2B_API_KEY=... python build.py
   ```
   **Re-run this whenever `sandbox_template/template.py` changes.** Sandboxes keep booting the old
   build of the same name until you do, with no error. To try changes without touching the live
   template, build under another name (`E2B_TEMPLATE=claude-code-test python build.py`) and point
   the bot's `E2B_TEMPLATE` env var at it.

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

## Optional: GitHub access

Each request mints a GitHub App **installation token** in the Vercel function
(`bot/github_app.py`) and hands only that token to the sandbox. The App's private key never enters
the sandbox. Without these env vars the feature is off and the bot behaves as before. If they are
set but minting fails, the bot still answers and adds a note to its reply saying GitHub access is
unavailable.

### Security model (read this first)

Anyone who can @mention the bot can run arbitrary prompts **and arbitrary code** in the sandbox,
and that code can read `$GH_TOKEN`. E2B allows outbound network by default, so the token can be
sent anywhere (`curl`, `python`, an attacker-controlled git remote), or simply echoed into the
Slack reply. Nothing in the sandbox prevents that. Treat every token as handed to every person in
every channel the bot is in, for up to an hour. The boundary that actually holds is what GitHub
refuses to do with it, so the App's permissions, the repos it is installed on, and the branch
rulesets below are the real controls.

The one in-sandbox guardrail is a Claude Code `PreToolUse` hook (`bot/push_guard.py`) that blocks
force-push and remote branch deletion. It string-matches Bash commands, so it catches the agent
making a bad call. It does not stop an attacker: an alias, a shell function, or `G=push; git $G -f`
gets past it.

### 1. Create the GitHub App

GitHub → Settings → Developer settings → GitHub Apps → New GitHub App (webhook can be disabled).

| Permission        | Access         | Why                                                                     |
| ----------------- | -------------- | ----------------------------------------------------------------------- |
| `contents`        | Read and write | clone, commit, push branches                                            |
| `pull_requests`   | Read and write | open and comment on PRs                                                 |
| `metadata`        | Read           | required by GitHub                                                      |
| `workflows`       | **None**       | would let injected code rewrite CI and escalate into Actions secrets    |
| `administration`  | **None**       | would let it remove branch protection                                   |

For the agent to read issues in private repos, also grant `issues: Read`. It isn't required for
anything else.

Install it on **Only select repositories**, and generate a private key (`.pem`).

### 2. Protect each default branch

Repo → Settings → Rules → Rulesets → New branch ruleset, target the default branch:
require a pull request with 1 approval, block force pushes, restrict deletions, and leave the
bypass list **empty**. The token can still force-push or delete *other* branches; only the hook
discourages that.

### 3. Set the env vars

Base64-encode the key to one line first. Multiline env vars don't survive the round trip cleanly,
and the bot expects base64 and decodes it:

```sh
base64 -i your-app.private-key.pem | tr -d '\n' | pbcopy
```

| Var                      | Contents                                                                        |
| ------------------------ | ------------------------------------------------------------------------------- |
| `GITHUB_APP_ID`          | numeric App ID, e.g. `123456`                                                   |
| `GITHUB_INSTALLATION_ID` | numeric installation ID (the number at the end of the installation's settings URL) |
| `GITHUB_APP_PRIVATE_KEY` | the App's `.pem`, **base64-encoded, single line**                               |

```sh
vercel env add GITHUB_APP_ID production
vercel env add GITHUB_INSTALLATION_ID production
vercel env add GITHUB_APP_PRIVATE_KEY production
```

Then rebuild the E2B template (it needs `gh`; see *One-time E2B setup*) and redeploy.

### Troubleshooting

- `401` when minting: wrong App ID or key, or the function's clock is skewed.
- `404` when minting: wrong `GITHUB_INSTALLATION_ID`, or the App isn't installed.
- `401` / "Bad credentials" from git or `gh` mid-run: the 1-hour token expired.
- Push rejected for a secret: GitHub push protection found a token in the commit.
- Push rejected touching `.github/workflows/`: expected, the App has no `workflows` permission.
