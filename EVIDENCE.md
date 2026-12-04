# Evidence

One proof for each requirement. Commands assume the server is running at http://127.0.0.1:8000.

## 1. Ingestion (pasted Markdown and URL)

```powershell
$body = @{ title = "Why idempotency matters"; body_markdown = "Retries are a fact of life. A publish system that posts twice loses trust. Use idempotency keys so one action stays one action." } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/posts -ContentType "application/json" -Body $body
```

Result: the post is stored and returned with `id: 1`. `POST /posts/from-url` stores a fetched page with `source_url` set.

## 2. Constraint profiles are enforced by code

```powershell
$bad = @{ post_id = 2; platform = "x"; text = ("a" * 300) } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/variants -ContentType "application/json" -Body $bad
```

Result (HTTP 422, nothing stored). The server names the broken rule:

```
max_length: 300 chars exceeds the 280 limit for x
```

`GET /variants` afterwards still lists only the 3 valid drafts, so a rule-breaking variant never reaches review.

## 3. Generation makes one variant per platform, without duplicates

`POST /posts/2/variants` creates x, telegram and linkedin variants (all `draft`). Calling it a second time creates nothing: `GET /variants` still returns exactly 3.


## 4. Review workflow: only approved variants can be scheduled

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/variants/1/approve
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/variants/2/reject
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/variants/2/approve
```

Result: variant 1 becomes `approved`, variant 2 becomes `rejected`. Approving the rejected variant is refused (HTTP 409):

```
cannot move a variant from 'rejected' to 'approved'
```

Editing a variant re-runs the constraint validator, so a rule-breaking edit is blocked (HTTP 422):

```
tone: 'omg' is not allowed for linkedin (professional)
```

Scheduling an unapproved (draft) variant is refused (HTTP 409):

```powershell
$when = @{ scheduled_at = "2027-01-01T10:00:00Z" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/variants/3/schedule -ContentType "application/json" -Body $when
```

```
only approved variants can be scheduled (this one is 'draft')
```

## 5. Scheduling the same variant and slot is idempotent

Scheduling approved variant 1 for 10:00 UTC twice, and once more as 16:00+06:00 (the same moment), always returns the same slot:

```
status          : pending
id              : 1
scheduled_at    : 2027-01-01T10:00:00Z
variant_id      : 1
idempotency_key : 1:2027-01-01T10:00:00+00:00
```

The key is built from the variant id and the UTC time, so equal moments always produce equal keys. The `idempotency_key` column is also UNIQUE in the database as a second safety net.


## 6. Adapter layer: one interface, one real adapter, two mocks

`SocialPublisher` (`app/publishers/base.py`) has one method, `publish(text, idempotency_key)`. Implementations: `TelegramPublisher` (real), `MockXPublisher` and `MockLinkedInPublisher` (record to the `mockpost` table). The app only calls `get_publisher()` (`app/publishers/registry.py`), which reads `PUBLISHER` from the environment.

Swapping the adapter changes configuration only:

```powershell
$env:PUBLISHER = "telegram"
.\.venv\Scripts\python.exe -c "from app.publishers.registry import get_publisher; p = get_publisher(); print(type(p).__name__, p.name)"
$env:PUBLISHER = "mock_x"
.\.venv\Scripts\python.exe -c "from app.publishers.registry import get_publisher; p = get_publisher(); print(type(p).__name__, p.name)"
```

```
TelegramPublisher telegram
MockXPublisher mock_x
```

The same `publish_slot(1)` call from `app/publish_service.py` published through the mock when `PUBLISHER=mock_x`:

```
first : external_url='mock://mock_x/2' ... result='success'
```

An unknown name fails loudly:

```
ValueError: unknown PUBLISHER 'tiktok'. Choose one of: telegram, mock_x, mock_linkedin
```

## 7. Idempotent publish to the real target

Variant 3 was approved and scheduled (slot 2), then published twice through the real Telegram adapter:

```powershell
$env:PUBLISHER = "telegram"
.\.venv\Scripts\python.exe -c "from app.publish_service import publish_slot; f = publish_slot(2); print('first :', f.result, f.external_url, f.error); print('second:', publish_slot(2))"
```

```
first : success https://t.me/studiotesttakanashi/4 None
second: None
```

The channel shows exactly one new message, and the link opens it. The second call returns `None` because the slot is already `done`. Two further layers protect this: the adapter stores each idempotency key in the `sentmessage` table and returns the saved link on a repeat, and the key columns are UNIQUE in the database.

The same check at adapter level, with the same key sent twice:

```
first : PublishResult(success=True, external_url='https://t.me/studiotesttakanashi/3', error=None)
second: PublishResult(success=True, external_url='https://t.me/studiotesttakanashi/3', error=None)
rows stored: 1
```

## 8. Durable scheduling: a worker killed mid-publish resumes with zero duplicates

The worker (`app/worker.py`) polls the database for due slots. Slots live in the `slot` table, so scheduled work survives a restart. Publishing first claims a slot with one atomic SQL update (`pending` to `publishing`), so two workers can never publish the same slot. On startup the worker moves slots left in `publishing` (a worker died) back to `pending`.

To make the crash easy to cause, the mock adapter has a test hook, `MOCK_PUBLISH_DELAY_SECONDS`, that makes it wait before posting.

Steps: slot 8 was scheduled in the past (already due). The worker was started with a 60 second delay and killed with Ctrl+C about 10 seconds later, in the middle of the publish:

```powershell
$env:PUBLISHER = "mock_x"
$env:MOCK_PUBLISH_DELAY_SECONDS = "60"
.\.venv\Scripts\python.exe -m app.worker
```

State after the crash:

```
slot 8 status: publishing
attempts for slot 8: 0
```

The worker was then restarted without the delay:

```powershell
Remove-Item Env:MOCK_PUBLISH_DELAY_SECONDS
.\.venv\Scripts\python.exe -m app.worker
```

```
worker started, recovered 1 stuck slot(s)
attempted 1 slot(s)
```

Final state:

```
slot 8 status: done
attempts for slot 8: [('success', 'mock://mock_x/8')]
mock posts for slot 8: 1
```

One successful attempt and one stored post: the crash caused no duplicate.

## 9. One command start, and a real publish through Docker (Probe 4)

```powershell
docker compose up --build
```

This starts the API (which first seeds a sample post with three draft variants) and the worker, sharing one database volume. Variant 1 was approved and scheduled two minutes ahead:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/variants/1/approve
$t = (Get-Date).ToUniversalTime().AddMinutes(2).ToString("yyyy-MM-ddTHH:mm:ssZ")
$w = @{ scheduled_at = $t } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/variants/1/schedule -ContentType "application/json" -Body $w
```

After the scheduled time, the worker container published it to the real Telegram channel. `GET /history`:

```
slot_id          : 1
variant_platform : x
result           : success
external_url     : https://t.me/studiotesttakanashi/5
error            :
```

Worker log (`docker compose logs worker`):

```
worker-1  | worker started, recovered 0 stuck slot(s)
worker-1  | attempted 1 slot(s)
```

The link opens the live message in the channel, and the channel shows exactly one new message.

## 10. Secrets stay out of the repository

`.env` is listed in `.gitignore` and `.dockerignore`, and `.env.example` (placeholder values only) is the file that ships. Checks run against the full git history:

```powershell
git ls-files | Select-String -Pattern "^\.env$"
$tok = (Select-String -Path .env -Pattern '^TELEGRAM_BOT_TOKEN=(.*)$').Matches.Groups[1].Value
"token length: " + $tok.Length
git log --all -p | Select-String -SimpleMatch $tok -Quiet
git log --all -p | Select-String -SimpleMatch "TELEGRAM_CHAT_ID" -Quiet
```

Results:

```
(no output)          <- .env is not a tracked file
token length: 46     <- the real token was loaded for the check
(no output)          <- the token appears nowhere in the git history
True                 <- control: the same search does find other text
```

The token itself is never printed. Docker also reads settings at run time from the environment, so no secret is baked into the image.