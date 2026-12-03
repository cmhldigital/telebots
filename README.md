# Santa’s Call & Wish Hotline

Telegram chatbot for the **marketplace by City Mart** Christmas booth. The prop phone is the discovery point. A parent scans the branch QR and taps **Start** in Telegram.

## Customer and staff journey

| Touchpoint | What happens |
|---|---|
| Booth QR | The Telegram link passes the branch code. The bot confirms the branch and records a Start event. |
| Santa chat | Parent picks မြန်မာ or English, enters a one-word first name or nickname, then types a wish or completes one of three starters. |
| Preview and reveal | Parent checks the name and wish before tapping Create my Wish Card. The bot sends a 1080 × 1350 card with a unique Wish ID, a Santa seal, and #CallAndWish. |
| Facebook | Parent saves the image, opens the pinned campaign post, adds the card and #CallAndWish as a comment, and shows the live comment at the original branch. |
| Booth redemption | Staff checks the comment and records the Wish ID in Telegram before handing out one 5,000 MMK voucher. |

The implementation follows TGL Kitchen Oracle’s Python polling worker, guided Telegram buttons, and Pillow card rendering. The wish is rendered from a fixed design and uses bundled Inter and Noto Sans Myanmar fonts. There are no AI service credentials to configure. The logo slot uses a text wordmark until the approved Marketplace PNG is supplied.

## Run the demo

1. Register a dedicated bot with [@BotFather](https://t.me/BotFather) using `/newbot`. Copy its token directly to your local `.env` or hosting secrets.
2. From this folder, create the local environment and copy the settings file.

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env
   ```

3. Set `TELEGRAM_BOT_TOKEN`. Keep `DEMO_MODE=true` and run `python bot.py`. Open the bot in a private Telegram chat and tap Start. Demo cards are marked as samples and the Facebook CTA is hidden.
4. To test staff functions, send `/whoami` to the bot. Put the returned numeric Telegram account ID in `demo.staff_ids` in `branches.json`, restart the worker, and use a demo Wish ID.

## Configure the live campaign

| Input | Where to set it |
|---|---|
| Telegram bot token | `TELEGRAM_BOT_TOKEN` |
| Branch codes, customer-facing names and authorised staff IDs | `branches.json` |
| Exact link to the pinned campaign post | `FACEBOOK_POST_URL` |
| Opening and closing dates in YYYY-MM-DD, inclusive, Myanmar time | `CAMPAIGN_START` and `CAMPAIGN_END` |
| Later last date for collecting vouchers, if approved | `REDEMPTION_END` |
| Approved Marketplace artwork, preferably a transparent PNG | `MARKETPLACE_LOGO` |
| Additional English or Myanmar moderation terms, one per line if supplied | `MODERATION_TERMS_FILE` |
| Approved extra cap across stores, if applicable | `MAX_REDEMPTIONS_PER_ACCOUNT`. Default `0` permits one redemption per Wish ID. For a positive cap, set a private `ACCOUNT_KEY` of at least 32 bytes and keep it unchanged throughout the campaign. Decide before issuing live cards. |

Replace the demo branch completely. Each live branch needs at least one staff ID. Example values below are illustrative.

```json
{
  "branch_01": {"name": "Marketplace Branch 01", "staff_ids": [123456789]},
  "branch_02": {"name": "Marketplace Branch 02", "staff_ids": [234567890]}
}
```

Set `DEMO_MODE=false` when the live settings are ready. Use one continuously running worker per token. The supplied Dockerfile installs Myanmar text-shaping dependencies and verifies their availability. On a host with Pillow and RAQM working already, `python bot.py` is sufficient. Mount a persistent data directory and set `DB_PATH` inside the mount. Keep it backed up using a SQLite-consistent backup, or back up the database with the worker stopped. Avoid restarting in the middle of a busy booth period because draft chats reset on restart.

### Generate and test each booth QR

```sh
python tools.py qr ACTUAL_BOT_USERNAME
```

The command creates one PNG per branch and a CSV of links. Use the correct QR on each printed sign. It contains `https://t.me/<bot_username>?start=<branch_code>`. A printed link records the branch code, so use staff verification to establish the shopper is at the booth. Test the final print on a phone and check the branch name after tapping Start. Use the final Facebook post to confirm that customers can attach an image in comments.

Suggested booth sign copy

> **Call & Wish**  
> Pick up Santa’s phone, then scan to make a Christmas wish.  
> With a parent or guardian, save your card and share it on our Facebook post. Show your live comment to staff for your 5,000 MMK voucher.

## Booth staff procedure

1. Ask the parent to open their live comment on the official campaign post. Check #CallAndWish, the attached card, and its clearly visible Wish ID. Ask them to show the same card in their Telegram chat if needed.
2. Hold a voucher ready. In your own private chat with the bot, send `/redeem CW-2026-1234ABCD` using their real ID. Tap **Confirm redemption**.
3. Hand over the voucher only after the bot says **RECORDED**. An already recorded ID does not qualify again. If confirmation times out, use `/check <Wish ID>`, check the handover with the booth lead, and avoid issuing a second voucher.
4. At shift close, reconcile the staff voucher tally against recorded redemptions. When the booth has no stock left, pause handover and follow the campaign lead’s instruction.

The bot checks branch permissions, dates, and the Wish ID. Staff verifies the comment by viewing the live Facebook post. A Facebook API integration and a POS connection are outside this implementation.

## Reporting and content review

Run `python tools.py report --output wishes.csv` against the campaign database. The Wish ID CSV includes branch, language, creation time and redemption time. The second CSV contains Start events by branch and Myanmar calendar date. Start events count taps, including repeat visits, and issued IDs can include an interrupted card upload. Use the log for booth activity and recorded redemptions. Facebook comment volume comes from the post itself.

The bot checks the 120-character wish limit, common contact patterns, and blocked terms. Rules can miss names, addresses or unsuitable wording. Review the Myanmar wording and campaign terms before printing or launch, test both scripts on actual devices, and have the parent review the public card. The database keeps IDs, branch, language, timestamps, and staff account ID for completed redemptions. It stores a pseudonymous account reference only when the optional account cap is used. The bot clears the name and wish from its draft after delivery, on cancellation, or when the customer starts again. Telegram retains chat messages under its own settings. Agree how long to keep the redemption register with the campaign owner.

## Package contents

- `bot.py`, `campaign.py`, `copybook.py` and `card.py` implement the chat, campaign controls and renderer.
- `tools.py` generates the QR codes, sample cards and reports.
- `samples/` includes English and Myanmar card examples.
- `Dockerfile`, `requirements.txt`, `.env.example` and `branches.json` cover setup.
