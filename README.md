# blobrary

Publish agent-made artifacts (HTML / Markdown / ZIP / folders) as shareable,
mobile-friendly URLs hosted on Azure Blob Storage — like a tiny internal
"Claude artifacts" or "ChatGPT sites".

An agent (or a human) runs `./publish.py report.md`; the script normalizes the
input into a static site, uploads it to the storage account's static website
endpoint, and prints a URL like
`https://<account>.z13.web.core.windows.net/a/1a2b3c4d5e/` that anyone can
open on their phone.

## Security model: public-by-obscurity

URLs are unguessable (80 bits of random slug), but **anyone with the link can
view the artifact** — same as an unlisted YouTube video or a shared Claude
artifact. There is no login. Don't publish secrets. Artifacts auto-delete
after `ARTIFACT_TTL_DAYS` (default 30).

## Prerequisites

- macOS/Linux with `python3`
- [Azure CLI](https://learn.microsoft.com/en-us/cli/azure/install-azure-cli):
  `brew install azure-cli`

## Setup

```sh
az login                                      # you authenticate, the CLI caches the session
./infra/setup.sh                              # idempotent; creates one resource group
```

`setup.sh` creates, in a dedicated resource group (`blobrary-rg` by default):

- a `Standard_LRS` hot-tier storage account (name auto-generated, override with
  `STORAGE_ACCOUNT=<name>`)
- static website hosting on the `$web` container (`index.html` + `404.html`)
- a lifecycle rule that deletes artifacts under `a/` after 30 days
  (override with `ARTIFACT_TTL_DAYS=<n>`)
- an RBAC grant giving your account `Storage Blob Data Contributor` on that
  storage account (required for publishing; nothing is granted beyond it)
- `blobrary.env` in the repo root (gitignored, `chmod 600`) with the account
  name and endpoint

Region defaults to `eastasia` (Hong Kong); override with `LOCATION=<region>`.

### Share one deployment instead of creating a new one

`blobrary.env` is gitignored and machine-specific, so a fresh clone has no
deployment configured. If a teammate should publish to **your** storage
account (she signs in with the same Azure account), don't let her run
`infra/setup.sh` — that provisions a second account. Instead, send her the 3
lines of your `blobrary.env` (storage account name, resource group, endpoint —
nothing secret, all visible in artifact URLs anyway); she pastes it into her
clone root, runs `az login`, and `publish.py` works immediately.

## Usage

```sh
./publish.py report.md                         # markdown -> rendered HTML page
./publish.py page.html                         # HTML page as-is
./publish.py site.zip                          # unzipped into a mini-site (auto file index if no index.html)
./publish.py some/                             # whole directory
./publish.py plot.pdf                          # any other file is served directly
./publish.py update 1a2b3c4d5e report.md       # update an existing artifact in place (also accepts full URL)
./publish.py --slug weekly-report report.md    # create or update at a specific slug
./publish.py ls                                # list published artifacts
./publish.py rm 1a2b3c4d5e                     # delete one (also accepts full URL)
./publish.py catalog                           # rebuild the root catalog page
```

The bare endpoint (`https://<account>.z7.web.core.windows.net/`, no path)
serves an auto-maintained **catalog** of everything published — title, date,
size — rebuilt on every publish/update/rm. It doubles as the homepage of your
artifacts; expired or deleted entries drop off on the next rebuild.

The printed URL is the whole deliverable — paste it into chat, a ticket, or
open it on your phone.

## Agent-first: use from ChatGPT, Codex, Claude, or Kimi

This repo is built to be driven by any coding agent, not just its owner:

- `AGENTS.md` (repo root) tells an agent what blobrary is, when to publish,
  and the safety rules — Codex and other AGENTS.md-aware agents pick it up
  automatically.
- `skills/blobrary-publish/SKILL.md` is a complete, tool-agnostic skill with
  preconditions, exact commands, and troubleshooting. A copy under
  `.kimi-code/skills/` lets Kimi Code auto-discover it as a project skill.

A new user with her own Azure account (e.g. a friend you share this repo
with) needs only:

```sh
brew install azure-cli   # or the official installer for her OS
az login
./infra/setup.sh         # one-time, ~1 minute
```

From then on, "publish this for review" is all her agent needs to hear — it
reads the skill, runs `./publish.py <path>`, and hands back a viewable URL.

## How it works

- Everything under `a/<slug>/` in the `$web` container is served anonymously
  over HTTPS by Blob Storage's static website endpoint. No servers run
  anywhere; there is no app service, function, or VM.
- Markdown is rendered to a self-contained HTML page at publish time (the
  `markdown` pip package is installed on first use); ZIPs are extracted at
  publish time and, if they contain no `index.html`, get a generated file
  listing.
- Expected cost: storage is ~$0.02/GB-month, the first 100 GB/month of egress
  is free — this runs at well under $1/month for typical review traffic. Well
  within a $75/month credit.

## Caveats

- All artifacts share one origin. If you later build a gallery app on the same
  domain, sandbox artifact iframes (`sandbox="allow-scripts"`), because
  arbitrary JS in one artifact can reach same-origin data.
- The `*.web.core.windows.net` endpoint cannot be given a custom domain
  directly; that requires putting Azure Front Door or a CDN in front — fine
  to add later if you want prettier URLs.
