# vault-mcp-server

A generic MCP server that turns a personal Markdown knowledge base into tools callable by any MCP-compatible Agent (Claude Code, WorkBuddy, Cursor, Cline, ...).

Your notes stay private. The code is public; the data is yours.

## Features

- **Two data sources**: read a local folder directly, or point at your own GitHub repository — the server pulls `.md` files automatically through the GitHub API into a local cache and syncs incrementally by blob SHA.
- **No vector database**: keyword + frontmatter tag + wikilink search, fast and exact for personal notes full of precise numbers.
- **Three tools**: `search_notes`, `read_note`, `list_notes`.
- **Local stdio transport**: no cloud server required, no public port, no account.
- **Privacy by default**: token only via environment variable, never written to disk or logs; optional `VAULT_MCP_EXCLUDE` to hide sensitive paths.

## Install

```bash
pip install -e .
```

Or with `uvx` / `pipx` once published.

## Configure

Copy `.env.example` to `.env` and choose **one** mode:

**Mode A — local folder**

```dotenv
VAULT_PATH=/path/to/your/notes
```

**Mode B — GitHub repository (private repo supported)**

```dotenv
GITHUB_REPO=owner/your-knowledge-base
GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxx
# optional: GITHUB_BRANCH=main
# optional: VAULT_MCP_SYNC_TTL=300
```

The GitHub token only needs **Contents: Read** permission (fine-grained PAT). On first run the server fetches all `.md` blobs into `~/.cache/vault-mcp/<owner>__<repo>/`; afterwards it compares tree SHAs and downloads only changed files. Search always reads the local cache, so it works offline and does not hit API rate limits on every query.

Both variables set → `VAULT_PATH` wins.

Verify your setup:

```bash
vault-mcp --check
vault-mcp --sync     # force an incremental sync in GitHub mode
```

## Connect to an Agent

Add to your MCP client config (`mcpServers`):

```json
{
  "mcpServers": {
    "vault": {
      "command": "vault-mcp",
      "env": {
        "GITHUB_REPO": "owner/your-knowledge-base",
        "GITHUB_TOKEN": "your-read-only-token"
      }
    }
  }
}
```

For local mode, replace `env` with `{"VAULT_PATH": "/path/to/your/notes"}`.

## Security notes

- Never commit `.env`, tokens, or your personal notes to this repository.
- Use `VAULT_MCP_EXCLUDE` (comma-separated path prefixes) to keep sensitive files out of Agent reach.
- Revoking or rotating the token is a single environment-variable change; delete the cache directory to purge local copies.

## License

MIT
