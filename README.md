# Reel Automation

A private Telegram bot pipeline:

1. Send a public YouTube Shorts or Instagram Reel URL to Telegram.
2. Cloudflare Worker validates the sender and URL.
3. Worker triggers GitHub Actions using `repository_dispatch`.
4. GitHub Actions downloads with `yt-dlp`, converts with FFmpeg, and sends the MP4 back to Telegram.

## Output

- MP4, H.264 video + AAC audio
- 1080 × 1920 (9:16)
- Center crop to fill the vertical frame
- No subtitles or watermark
- Original audio retained

## Important limits

Telegram's hosted Bot API currently allows bots to upload videos up to 50 MB. The job first encodes at CRF 23 and retries at CRF 28 if the result is too large. If it remains over the limit, the bot reports the issue instead of silently failing. Duration is not capped by this project, but very long videos may exceed Telegram's file limit or the GitHub Actions job timeout.

`yt-dlp` supports YouTube and Instagram extractors, but either platform can change its access mechanisms. Instagram may require login cookies for some posts; this initial version handles public links and does not bypass private content, login walls, or access controls. Only process content you own or are authorized to download and reuse.

## 1. Create the Telegram bot

- Open Telegram and message `@BotFather`.
- Run `/newbot` and copy the bot token.
- Send `/start` to your bot once.
- Obtain your numeric Telegram user ID (for example, using a trusted ID bot).

## 2. Configure GitHub

Create a repository named `reel-automation` and push this project.

Add this repository secret:

- `TELEGRAM_BOT_TOKEN`: the token from BotFather.

Create a **fine-grained personal access token** limited to this repository with:
- Repository permissions → Contents: Read and write.

This token is used by the Cloudflare Worker to trigger `repository_dispatch`. Do not put it in repository files.

## 3. Deploy the Cloudflare Worker

Install Wrangler and authenticate:

```bash
npm install -g wrangler
wrangler login
wrangler deploy
```

Set Worker secrets (use strong random values for the webhook secret):

```bash
wrangler secret put TELEGRAM_BOT_TOKEN
wrangler secret put TELEGRAM_WEBHOOK_SECRET
wrangler secret put GITHUB_TOKEN
wrangler secret put ALLOWED_TELEGRAM_USER_ID
```

Set the repository variable in `wrangler.toml` or in the Cloudflare dashboard:

```toml
[vars]
GITHUB_REPOSITORY = "YOUR_GITHUB_USERNAME/reel-automation"
```

Deploy again after changing the configuration:

```bash
wrangler deploy
```

## 4. Register the Telegram webhook

Use the deployed `workers.dev` URL and the same secret value configured as `TELEGRAM_WEBHOOK_SECRET`:

```bash
curl -X POST "https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook" \
  -d "url=https://<YOUR_WORKER>.<YOUR_SUBDOMAIN>.workers.dev/" \
  -d "secret_token=<TELEGRAM_WEBHOOK_SECRET>"
```

Telegram sends the secret in the `X-Telegram-Bot-Api-Secret-Token` header. The Worker checks it and checks the sender's numeric Telegram user ID.

## 5. Test

Send a public YouTube Shorts URL or Instagram Reel URL to your bot. The bot should acknowledge the request, then send progress messages and the converted video.

## Troubleshooting

- **GitHub returns 404/422:** check `GITHUB_REPOSITORY`, token scope, and Contents write permission.
- **YouTube extraction fails:** update `yt-dlp`; YouTube extraction can change and may require a newer yt-dlp/EJS runtime.
- **Instagram extraction fails:** the Reel may require login or may not be publicly accessible to yt-dlp.
- **Telegram rejects the output:** the hosted Bot API upload limit is 50 MB. The workflow retries with stronger compression, then reports the limit if it still cannot fit.
- **No workflow starts:** confirm `.github/workflows/process.yml` is committed to the default branch and the dispatch event type is exactly `process_video`.

## Security

- Keep the repository private if you prefer not to expose source and workflow metadata.
- Never commit bot tokens, GitHub tokens, cookies, or webhook secrets.
- Keep `ALLOWED_TELEGRAM_USER_ID` configured. The Worker intentionally rejects all users if it is unset.
- Do not enable arbitrary URL downloads; the Worker allowlists YouTube and Instagram hostnames.
