# Social Media Studio

Turns one blog post into a scheduled multiplatform social campaign. The system makes one variant per platform, a person approves each variant, and a scheduler publishes each approved variant exactly once.

Built for the FlyRank Backend Track capstone. Python, FastAPI, SQLite, no paid services.

## What it does

1. **Ingest** a blog post (pasted Markdown or a URL). The stored post is the single source of truth.
2. **Generate** one variant per platform (X, Telegram, LinkedIn) from templates.
3. **Validate** every variant against its platform's constraint profile: max length, hashtag count, and tone (banned phrases). A rule-breaking variant is rejected with an error that names the broken rule, before it reaches review.
4. **Review**: a variant is `draft`, then `approved` or `rejected`, then `published`. Only approved variants can be scheduled.
5. **Schedule** an approved variant at a time. The same variant and time always map to one slot (idempotency key).
6. **Publish** through one `SocialPublisher` interface: Telegram (real) and two mock adapters (X, LinkedIn). A polling worker publishes due slots, and every attempt is recorded in the publish history.

## Architecture

```
[blog post: URL or markdown]
        |
        v
  ingest + store  --->  variant generator  --->  constraint validation
                                                       |
                                                       v
                                  review: draft -> approved | rejected
                                                       |
                                                       v
                                 slot table (durable schedule, in SQLite)
                                                       |
                                                       v
                          worker: claim slot -> SocialPublisher.publish()
                                                       |
              +----------------------------------------+---------------+
              |                                        |               |
        TelegramPublisher (real)             MockXPublisher   MockLinkedInPublisher
              |                                        |               |
              +----------------------------------------+---------------+
                                                       |
                                                       v
                         publish_attempts (history): one slot = one post
```

The app only calls `get_publisher()` (`app/publishers/registry.py`). Which adapter it gets is set by the `PUBLISHER` environment variable, so swapping adapters is a configuration change.

### Why a repeated publish does not post twice

- Each slot has an idempotency key: `variant_id:scheduled_time_utc`. The column is UNIQUE.
- The worker claims a slot with one atomic update (`pending` to `publishing`). Only one caller can win.
- Each adapter remembers keys it has already published and returns the saved link instead of posting again.
- On startup the worker puts slots left in `publishing` (a worker that died) back to `pending`.

## Run it

Requirements: Python 3.10 or newer.
### Quick start (one command, needs Docker)

```bash
docker compose up --build
```

This starts the API on http://127.0.0.1:8000 and the worker, which share one database volume. On startup the API seeds a sample post with three draft variants, so there is something to try right away. No account is needed: it defaults to the mock adapter (`PUBLISHER=mock_x`). To publish to a real Telegram channel, copy `.env.example` to `.env` and fill in the Telegram values first.

Try it (PowerShell):

```powershell
# 1. approve variant 1 and schedule it two minutes from now
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/variants/1/approve
$t = (Get-Date).ToUniversalTime().AddMinutes(2).ToString("yyyy-MM-ddTHH:mm:ssZ")
$w = @{ scheduled_at = $t } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/variants/1/schedule -ContentType "application/json" -Body $w

# 2. after the scheduled time, look at the publish history
Invoke-RestMethod -Uri http://127.0.0.1:8000/history
```

Or open http://127.0.0.1:8000/docs and use the interactive page.

Stop with `Ctrl+C`, then `docker compose down` (add `-v` to also delete the database for a fresh start).

The rest of this section describes running without Docker.
### 1. Install

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

macOS / Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

### 2. Configure

Edit `.env`. To try the system without any account, set `PUBLISHER=mock_x`. For the real target, create a Telegram bot with @BotFather, create a channel you own, make the bot an admin, and set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (for example `@your_channel`).

| Variable | Meaning |
|---|---|
| `PUBLISHER` | `telegram`, `mock_x` or `mock_linkedin` |
| `TELEGRAM_BOT_TOKEN` | Bot token from @BotFather (never commit it) |
| `TELEGRAM_CHAT_ID` | Channel username or id |
| `DATABASE_URL` | Defaults to `sqlite:///./studio.db` |
| `WORKER_POLL_SECONDS` | How often the worker looks for due slots |
| `MOCK_PUBLISH_DELAY_SECONDS` | Test hook: makes mock adapters wait before posting |

### 3. Start the API and the worker (two terminals)
(Run the seed first if you want sample data: `.\.venv\Scripts\python.exe -m app.seed`.)
```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app
```

```powershell
.\.venv\Scripts\python.exe -m app.worker
```

(On macOS / Linux use `.venv/bin/python` instead of `.\.venv\Scripts\python.exe`.)

Interactive docs: http://127.0.0.1:8000/docs

## API

| Method | Path | Purpose |
|---|---|---|
| POST | /posts | Ingest pasted Markdown |
| POST | /posts/from-url | Ingest a post from a URL |
| GET | /posts/{id} | Read a stored post |
| POST | /posts/{id}/variants | Generate variants for all platforms |
| POST | /variants | Create a variant by hand (validated) |
| GET | /variants | List variants (`?status=draft`) |
| PATCH | /variants/{id} | Edit text (re-validated, resets to draft) |
| POST | /variants/{id}/approve | draft to approved |
| POST | /variants/{id}/reject | draft to rejected |
| POST | /variants/{id}/schedule | Schedule an approved variant (409 otherwise) |
| GET | /history | Publish attempts (`?slot_id=8`) |

## Constraint profiles

| Platform | Max length | Max hashtags | Tone rule |
|---|---|---|---|
| telegram | 4096 | 3 | conversational |
| x | 280 | 2 | punchy, casual |
| linkedin | 3000 | 5 | professional (banned casual phrases) |

## Evidence

See `EVIDENCE.md` for a proof of each requirement, and `BUILDLOG.md` for how AI was used.

## Known limitations

- Telegram has no idempotency of its own. If the process is killed after Telegram accepts a message but before the key is saved, a restart would send it again. The mock adapters and database writes do not have this gap.
- The recovery step assumes one worker at a time.
- The adapter is chosen by configuration for the whole run, not per variant platform.
- Tone is enforced with banned phrases per platform, which is simple and incomplete.
- URL ingestion keeps only the page title and paragraph text.
- Times are stored in UTC. A time sent without a timezone is treated as UTC.
- No authentication on the API.
- 