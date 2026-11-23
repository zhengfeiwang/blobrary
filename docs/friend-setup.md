# Joining blobrary — setup guide

**blobrary** turns anything your coding agent makes — a markdown report, an
HTML page, a zip of files — into a link you can open on your phone. Like a
tiny internal version of ChatGPT sites or Claude artifacts.

You're joining an existing deployment, so setup is ~5 minutes and mostly
copy-paste.

## 1. Install the Azure CLI

macOS:

```sh
brew install azure-cli
```

Windows: `winget install -e --id Microsoft.AzureCLI`, then use `python`
instead of `python3` / `./publish.py` in the commands below.

## 2. Clone the repo

```sh
git clone https://github.com/zhengfeiwang/blobrary.git
cd blobrary
```

## 3. Sign in

```sh
az login
```

Use the shared Azure account (a browser window opens for authentication).
The session is cached on your machine; you only repeat this when it expires.

## 4. Point your clone at the shared deployment

`blobrary.env` is gitignored, so create it with these exact lines:

```sh
cat > blobrary.env <<'EOF'
STORAGE_ACCOUNT=blobrary33daae72
RESOURCE_GROUP=blobrary-rg
ENDPOINT=https://blobrary33daae72.z7.web.core.windows.net/
EOF
```

Do **not** run `infra/setup.sh` — that would provision a second storage
account instead of joining this one.

## 5. Verify

```sh
./publish.py ls
```

If you see an existing artifact URL, everything works. Nothing else to
install — Python 3 already ships with macOS/Linux.

## Everyday use

Tell your agent to publish, in whatever words you like:

> "Write a short status report and publish it so I can read it on my phone."

> "Build an HTML dashboard for these numbers and give me a link."

> "Publish `prototype.zip` and send me the URL."

The agent reads `AGENTS.md` / `skills/blobrary-publish/SKILL.md` in the repo,
runs one command, and hands you back a URL like
`https://blobrary33daae72.z7.web.core.windows.net/a/1a2b3c4d5e/` — open it
anywhere. Useful commands:

```sh
./publish.py <file.md|file.html|file.zip|folder>   # publish, prints URL
./publish.py ls                                    # list everything published
./publish.py rm <slug>                             # delete one artifact
```

If your agent (e.g. ChatGPT web) can't read the repo directly, paste it the
contents of `skills/blobrary-publish/SKILL.md` once, then ask.

## Three things to know

- **Links are public to holders.** Anyone with the URL can view an artifact —
  never publish secrets, credentials, or `.env` files.
- **Links expire.** Artifacts auto-delete 30 days after publishing.
- **Shared space.** You and the owner publish into the same namespace; `ls`
  shows everything, and the Azure session on your machine can act as the
  shared account — treat it with care (`az logout` removes it).

Cost is negligible (pennies a month) — storage is ~$0.02/GB and the first
100 GB/month of traffic is free.
