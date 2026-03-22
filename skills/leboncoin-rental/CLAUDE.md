# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Leboncoin Rental Assistant - Automates processing of Leboncoin rental inbox messages with:
- Browser automation via Playwright (persistent profiles, humanization delays)
- LLM-based extraction of renter information (name, age, work, guarantor, move-in date)
- Local SQLite persistence with full-text search and semantic embeddings (sqlite-vec)
- FastAPI backend for message CRUD and search operations
- French reply draft generation with explicit confirmation flow

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the API server
python3 -m uvicorn src.api.main:app --reload

# Check unread messages (CLI)
python3 -m leboncoin_rental.check_messages

# Run tests
python3 -m pytest tests/

# Run specific test
python3 -m pytest tests/test_leboncoin_login_state.py -v
```

## Architecture

```
src/
├── api/              # FastAPI REST API (auth, messages, search endpoints)
├── browser/          # Playwright browser manager, humanization
├── briefing/         # Message briefing generation
├── llm/              # Prompts, classifier, extractor, reply generator
├── openclaw/         # OpenClaw command handler (/leboncoin-rental)
├── parsers/          # HTML/message parsing utilities
├── services/         # Business logic (briefing, reply, templates, unread)
├── sources/          # Leboncoin source implementation
├── storage/          # SQLite DB, FTS, vector store, repositories
└── utils/            # Errors, logging, redaction, compliance
```

**Key flows:**
1. **Inbox check**: Browser → Leboncoin inbox → parse unread threads → extract messages
2. **Message parsing**: HTML → `parse_message_html()` → `RenterInfo` extraction via LLM
3. **Persistence**: `Message` → SQLite + embeddings via `sqlite-vec`
4. **Search**: Keyword (FTS5) or semantic (vector similarity) via `/api/search`
5. **Reply generation**: Template-based French drafts with confirmation state machine

**Security:**
- Legal acknowledgement required before automation (`data/legal-acknowledgement.json`)
- Captcha/2FA/device verification are manual handoff points (no bypass)
- No auto-send: reply workflow requires explicit confirmation

## Configuration

- `config/settings.yaml`: Database path, browser profile, Leboncoin URLs, LLM config
- `config/schema.sql`: SQLite schema with FTS5 and triggers
- Environment: `LEBONCOIN_EMAIL`, `LEBONCOIN_PASSWORD`, `API_CORS_ORIGINS`

## Models

- `Message`: Core message entity with extraction fields
- `RenterInfo`: Extracted renter data (age, gender, work, guarantor, etc.)
- `PropertyListing`: Rental listing metadata
- `ReplyTemplate`: French response templates
