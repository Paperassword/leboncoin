---
name: leboncoin-rental
description: "Automate unread Leboncoin rental inbox processing: fetch unread threads, parse/extract renter info, persist and search locally, generate French reply drafts with explicit confirmation before send."
---

# Leboncoin Rental Assistant

Use this skill to process Leboncoin rental messages end-to-end with local persistence and controlled reply drafting.

## Workflow

1. Reuse persistent profile under `profiles/` and open the Leboncoin inbox.
2. Fetch unread conversations, open each message detail, and parse sender/body/timestamp.
3. Extract renter fields (listing/name/age/gender/work-school/guarantor/move-in/duration).
4. Persist structured data to local SQLite and support local keyword/semantic search.
5. Generate French reply drafts from templates and message/listing context.
6. Keep send flow explicit: draft and confirmation first, real send only via direct send call.

## Required Behavior

1. Keep browser actions deterministic and auditable; use stable selectors and clear waits.
2. Handle captcha/2FA/device verification with manual handoff only (no bypass).
3. Do not store secrets in repository files.
4. Do not auto-send replies from briefing/check/reply draft entrypoints.
5. Command contract:
   - `/leboncoin-rental briefing`: run unread check + extraction and return briefing text.
   - `/leboncoin-rental check`: run unread check and optional local query summary.
   - `/leboncoin-rental reply --message-id ...`: produce draft + confirmation status summary.
   - `python3 -m leboncoin_rental.check_messages`: CLI unread-check entrypoint.

## Resources

- Source code: `src/`
- CLI entry module: `leboncoin_rental/check_messages.py`
- Runtime/config inputs: `config/`
- Persistent browser state: `profiles/`
- Validation and regression checks: `tests/`
