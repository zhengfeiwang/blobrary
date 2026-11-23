# AGENTS.md

This repo is **blobrary**: it publishes files and folders as shareable,
mobile-friendly URLs hosted on Azure Blob Storage static websites — like an
internal version of Claude artifacts or ChatGPT sites. An agent makes
something, publishes it, and hands a human one URL to review in a browser.

## When to use it

If you created something a human should look at — a report (Markdown), an HTML
page or dashboard, or a ZIP/folder of files — publish it and give the human
the printed URL. Exact commands, preconditions, and troubleshooting live in
[`skills/blobrary-publish/SKILL.md`](skills/blobrary-publish/SKILL.md); follow
that file.

## Hard rules for agents

- **Never publish secrets or credentials.** Blobrary URLs are public to anyone
  who has the link. Never publish `.env` files, `blobrary.env`, keys, tokens,
  or anything under `~/.ssh` / `~/.azure`. If unsure whether something is
  safe to share, ask the user first.
- Don't edit `infra/setup.sh`, `publish.py`, or `blobrary.env` unless the user
  explicitly asks.
- Published artifacts auto-delete after 30 days.

## Repo layout

- `publish.py` — the CLI: publish / ls / rm / catalog (run from repo root).
- The bare storage endpoint (no `/a/...` path) is an auto-maintained catalog
  of all published artifacts — point humans there to browse.
- `infra/setup.sh` — one-time Azure provisioning (`az login` required first);
  safe to re-run, it is idempotent.
- `skills/blobrary-publish/SKILL.md` — the full publishing workflow for agents.
