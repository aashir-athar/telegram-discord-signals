# Telegram → Groq → chart → Discord

Reads your Telegram group, asks Groq whether a message is a trade signal, draws the chart with your
`msnr_charts.py` style and posts it to Discord. Runs on GitHub Actions and restarts every 4 hours.

| File | What it is |
|---|---|
| `main.py` | the bot |
| `login.py` | run once on your PC to connect Telegram |
| `msnr_charts.py` | your chart code, lightly patched (rating, grade and "close %" are now optional) |
| `.github/workflows/signals.yml` | runs it on GitHub and restarts it |
| `fonts/` | Bebas Neue and Inter, so charts look right |

## 1. Get your Telegram API ID and hash
1. Open https://my.telegram.org and log in with your phone number. The code arrives inside the Telegram app.
2. Open **API development tools** and create an app. Any title and short name; platform **Desktop**.
3. Copy **api_id** and **api_hash**.

If the page only says `ERROR`, turn off VPN and ad blocker, or try another browser or mobile data.

## 2. Log in once from your PC
1. Install Python 3.12 or newer from python.org (on Windows tick **Add Python to PATH**).
2. In the project folder run:
   ```
   pip install telethon==1.46.0
   python login.py
   ```
3. Enter api_id, api_hash, your phone number (`+92...`), the code, and your 2-step password if you have one.
4. Copy the long **TG_SESSION** text. It also lists your groups with their ids.

> **TG_SESSION is full access to your Telegram account.** Put it only in GitHub Secrets. To cancel it:
> Telegram → Settings → Devices → end that session.

## 3. Your group (TG_CHATS)
Join the group with the same account first. Then use any one of these, comma-separated for several groups:

- public group: `https://t.me/groupname` or `@groupname`
- private invite link: `https://t.me/+AbCdEf...`
- private group "Copy message link": `https://t.me/c/1234567890/55`
- the id printed by `login.py`: `-1001234567890`

## 4. Other keys
- **Groq:** https://console.groq.com/keys → Create API key.
- **Discord webhook:** channel ⚙ → Integrations → Webhooks → New Webhook → Copy Webhook URL.
- **Twelve Data** (chart candles): register at https://twelvedata.com, copy the free API key.
  Without it, signals arrive as text with no chart.

## 5. Put it on GitHub
1. Create a new **public** repository. Private ones include only 2,000 free minutes a month on the Free plan;
   running all month needs about 43,000.
2. Upload all the files. The `.github` folder is hidden on some computers. If it is missing on GitHub, choose
   **Add file → Create new file**, name it `.github/workflows/signals.yml` and paste the content in.
3. **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Value |
|---|---|
| `TG_API_ID` | from step 1 |
| `TG_API_HASH` | from step 1 |
| `TG_SESSION` | from step 2 |
| `TG_CHATS` | from step 3 |
| `GROQ_API_KEY` | from step 4 |
| `DISCORD_WEBHOOK_URL` | from step 4 |
| `TWELVEDATA_API_KEY` | from step 4 |

Secrets stay hidden in a public repo. Never write them into a file.

## 6. Test, then start
1. **Actions** tab → **signal-forwarder** → **Run workflow** → tick the test box → Run.
   A `🧪 TEST` signal should appear in Discord, and the log should say `Telegram OK · Groq OK · Discord OK`.
2. **Run workflow** again without the tick. It is now live.

**To stop it:** Actions → signal-forwarder → `⋯` → **Disable workflow**, then cancel the running job.
Grey "cancelled" runs in the list are normal (the hourly safety net being replaced in the queue).
A test started while the bot is running waits until that run ends.

## What gets posted

| Message in the group | Discord |
|---|---|
| Buy/sell with entry, SL and TP (prices or pips) | signal with chart |
| Signal with no SL or TP, numbers that look wrong, or price far from market | orange warning with the original, no chart |
| "close now", "move SL to BE", "cancel", "TP1 hit" | blue trade update |
| An edited signal whose numbers changed | posted again as `UPDATED` |
| Chat, ads, analysis | nothing |

Python does the arithmetic, and rejects any number Groq returns that is not in the message.
For gold, 1 pip = $0.10, so 30 pips = $3 and 200 pips = $20.

## Optional settings
Add under **Settings → Secrets and variables → Actions → Variables** (`EXTRA_SENDERS` goes under Secrets).

| Name | Default | Meaning |
|---|---|---|
| `ADMINS_ONLY` | `1` | only group admins' messages count; `0` = everyone (risky) |
| `EXTRA_SENDERS` | | ids of non-admins whose signals you also want |
| `FORWARD_UPDATES` | `1` | `0` = signals only |
| `ENTRY_FROM` | `edge` | for a range: `edge` (nearest the stop), `mid`, or `first` (touched first) |
| `DEFAULT_SYMBOL` | `XAUUSD` | used when a message names no market |
| `CHART_TF` | `5min` | `1min`, `5min`, `15min`, `30min`, `1h` |
| `MAX_AGE_MIN` | `15` | older messages are not posted |

## Good to know
- **Picture-only signals are not read.** Text and picture captions are.
- **Groq free plan is small.** Groq's limits page listed 10 requests a minute and 100 a day per model;
  the bot uses two models and skips ordinary chat. Check yours at console.groq.com/settings/limits.
  If both run out, likely signals are still posted as "unverified".
- **Charts** are for gold and forex pairs. Silver, indices and others may post without one.
- **Twelve Data's free plan is for personal or internal use.** For a public or paid Discord, check their terms.
- **Restarts** leave a gap of about a minute. Messages from the gap are picked up by the next run.
- Follow your group's rules about reposting its signals.

## GitHub's rules, and the alternative
GitHub's terms say Actions should not be used for work unrelated to building, testing or deploying the
repository's software. A 24/7 bot can get the workflow or repository disabled. The same code runs on any
small Linux server (Ubuntu 24.04), restarting every 4 hours:

```bash
# copy the project to /opt/signals, then create /opt/signals/.env with the same names as the secrets
sudo apt install -y python3-venv
cd /opt/signals && python3 -m venv venv && venv/bin/pip install -r requirements.txt
sudo tee /etc/systemd/system/signals.service >/dev/null <<'EOF'
[Unit]
Description=Telegram to Discord signals
After=network-online.target
[Service]
WorkingDirectory=/opt/signals
ExecStart=/opt/signals/venv/bin/python -u main.py
Restart=always
RestartSec=10
[Install]
WantedBy=multi-user.target
EOF
sudo systemctl enable --now signals
```

Run it in **one place only**. The same `TG_SESSION` used in two places at once is cancelled by Telegram.

## Problems

| Log says | Fix |
|---|---|
| `Missing settings` | a secret is missing or misspelled |
| `TG_SESSION is no longer valid` / `two places at once` | run `login.py` again, update the secret |
| `cannot be opened` | join the group with that account, or use the id from `login.py` |
| `Cannot read the admin list` | set `EXTRA_SENDERS`, or `ADMINS_ONLY=0` |
| `listening to ...` but nothing posts | the sender may not be an admin; see `EXTRA_SENDERS` |
| `Groq ... HTTP 429` | free quota used up |
| `No candles` | check the Twelve Data key |
