# Build log: AI usage

I built this capstone with Claude as a step-by-step guide. Claude proposed the design and the code in small steps. I ran every command, read the output, and committed after each working step. This log records where the AI helped, where it was wrong, and what I changed.

## Where AI helped

- **Design.** Claude suggested the stack (FastAPI, SQLite, Telegram), the constraint profiles, the four-table data model, and the API list. I kept them and wrote them into `docs/DESIGN.md`.
- **Explaining the why.** I asked for explanations of the code, for example why the idempotency key column is UNIQUE, and how the adapter interface hides the platform from the app.
- **The idempotency design.** Three layers: a UNIQUE key on slots, an adapter that remembers keys, and an atomic claim step (`pending` to `publishing`) in the worker.

## Where AI was wrong, and what I did

1. **Timezone bug in scheduling.** Claude's first `schedule` code removed the timezone from the datetime before saving. My SQLModel version refuses naive datetimes, so the endpoint returned a 500 error. I found the cause by reading the traceback in the uvicorn window, and the fix was to keep times timezone-aware in UTC.
2. **Encoding bug.** The first generator code used a Unicode ellipsis character. PowerShell's `Set-Content` saved the file in a legacy encoding, and Python raised a `SyntaxError`. The fix was a plain `...` and a `limit - 3` budget so truncated text still fits the platform limit.
3. **Wrong plan about the scheduler.** Claude first suggested APScheduler. Later it changed the plan: the `slot` table already works as a durable job store, so a plain polling worker is simpler and avoids keeping two job stores in sync.
4. **Misleading test command.** A PowerShell command for listing variants showed an empty table because `Invoke-RestMethod` returns a JSON list as one object. Wrapping the call in parentheses fixed the display. The data was fine.
5. **First crash test did not crash.** The mock adapter finished too fast to interrupt, so the slot was published before I pressed Ctrl+C. Claude added a test hook (`MOCK_PUBLISH_DELAY_SECONDS`) and I repeated the test properly.

## My own mistakes

- **EVIDENCE.md got corrupted** when I pasted text into the terminal: the lines were joined, quotes turned curly, and the end was cut off. I rewrote the file in my editor instead.
- **README ended up in the wrong folder** and was committed three times (`docs/` and `app/`) because my editor creates new files in whichever folder is selected. I moved it to the project root with `git mv`.
- **`.idea/` was committed** by accident in the first commit. I added it to `.gitignore` and removed it from tracking.

## What I verified myself

I ran each test and read the real output before moving on: the blocked bad variant, the refused schedule for a draft, the repeated publish creating one Telegram message (I checked the channel), and the worker restart after a mid-publish kill (one success, no duplicate).

## Known weakness I understand

Telegram has no idempotency of its own. If the process dies after Telegram accepts a message and before my record is saved, a restart could post it again. This is listed in the README under known limitations.