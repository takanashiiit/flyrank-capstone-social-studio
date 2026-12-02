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