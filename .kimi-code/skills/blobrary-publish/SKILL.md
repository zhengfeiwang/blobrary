---
name: blobrary-publish
description: Publish an artifact (Markdown / HTML / ZIP / folder) as a shareable, mobile-friendly URL hosted on Azure Blob Storage — use when something you made needs human review in a browser
whenToUse: When the user asks to share, publish, preview, or get a link for something the agent created (report, page, dashboard, zip bundle) so a human can view it on desktop or mobile
---

# blobrary-publish

Publish a file or folder as a static website on Azure Blob Storage and return
one HTTPS URL the human can open anywhere (like an internal "Claude artifact"
or "ChatGPT site"). Markdown is rendered to HTML, ZIPs are extracted into a
mini-site, folders become a browsable site with an auto-generated index.

## Before you publish (preconditions)

Run from the blobrary repo root (the directory containing `publish.py`).

1. `blobrary.env` must exist in the repo root. It is gitignored and
   machine-specific, so a fresh clone does not have it. Two ways to get one:
   - **Join an existing deployment** (the owner shared their blobrary with
     you): paste the `blobrary.env` they gave you into the repo root, then
     `az login` with the owning account. Nothing else to set up — do NOT run
     `infra/setup.sh`, it would provision a second storage account.
   - **Bootstrap your own deployment**: ensure Azure CLI is installed
     (`az --version`; if missing: macOS `brew install azure-cli`, otherwise
     see Microsoft docs), log in (`az account show`; if not: `az login`),
     then run `./infra/setup.sh` and wait for it to finish. It creates one
     resource group, a storage account with static website hosting, a
     lifecycle rule (artifacts auto-delete after 30 days), and grants the
     signed-in user the blob-data role. First run takes ~1 minute.
2. `python3` must be available (macOS/Linux). On Windows use `py` or `python`.

## Publishing

```sh
./publish.py <path>          # macOS/Linux
python publish.py <path>     # Windows
```

- `<path>` may be a `.md` / `.markdown` file, an `.html` file, a `.zip`, a
  folder, or any other single file (served directly, e.g. PDF, PNG).
- The command prints one URL, e.g.
  `https://<account>.z7.web.core.windows.net/a/1a2b3c4d5e/`.
- If you can, sanity-check it before handing over: `curl -sI <url>` should
  return `HTTP/1.1 200 OK`.
- Give the human the URL exactly as printed. That URL is the entire handoff.

## Managing artifacts

```sh
./publish.py update <slug|url> <path>   # update an existing artifact in place (keeps the same URL)
./publish.py --slug <slug|url> <path>   # create or update at a specific slug
./publish.py ls                         # list all published artifact URLs
./publish.py rm <slug|url>              # delete one artifact (accepts slug or full URL)
./publish.py catalog                    # rebuild the root catalog page manually
```

The root endpoint (`<ENDPOINT>` with no path) serves an auto-maintained
catalog of all published artifacts — titles, dates, sizes — rebuilt on every
publish, update, and rm. Point humans there to browse everything; expired
artifacts drop off automatically on the next rebuild.

## Hard rules

- **Never publish secrets.** Blobrary URLs are public-by-obscurity: anyone with
  the link can view the content. Do NOT publish: `.env` files, `blobrary.env`,
  credentials/tokens/keys, `~/.ssh`, `~/.azure`, git internals, or anything the
  user has not agreed to share. When in doubt, ask the user first.
- Only publish content meant for human review.
- Do not modify `infra/setup.sh`, `publish.py`, or `blobrary.env` unless the
  user explicitly asks.
- Expect artifacts to expire: the lifecycle rule deletes them 30 days after
  publish. Tell the user if a link is meant to be long-lived.

## Troubleshooting

- `error: azure-cli not found` → install Azure CLI, then `az login`.
- Credentials / "not logged in" errors → `az login`, then retry.
- `You do not have the required permissions needed to perform this operation`
  mentioning Storage Blob Data roles → the blob-data role is missing; run
  `./infra/setup.sh` (it assigns the role; allow a few minutes for Azure to
  propagate before retrying).
- Everything under `a/` 404s but upload succeeded → lifecycle rule may have
  expired the artifact; just republish.
