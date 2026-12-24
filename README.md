# Local Paprika MCP

A local stdio MCP server for your Paprika Cloud Sync account. It has ten tools:
recipe search/get/create/update, categories, sync status, pantry get/add/update,
and pantry locations. The MCP client starts the process as needed; no port,
public server, background service, or OpenAI API key is needed.

## Install

Requires Python 3.11 or newer. From the cloned repository:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
```

## Sign in

From your own terminal, in the repository:

```sh
.venv/bin/python login.py
.venv/bin/python login.py --check
```

On macOS, `.venv/bin/python login.py --dialog` opens native email and hidden
password prompts instead of asking in the terminal.

Use your **Paprika Cloud Sync** email and password. The prompt hides the
password, which is discarded after login. Only the resulting token is stored
in `.local/token.json` (mode 0600, directory 0700, ignored by Git). The token
is a credential; do not share or commit it. `PAPRIKA_TOKEN` can override the
file. Login is separate from MCP tools so credentials never need to enter chat.
If authentication expires, run `login.py` again; the running server reads the
token file on each request.

## Connect to Codex

```sh
codex mcp add paprika -- "$PWD/.venv/bin/python" "$PWD/server.py"
```

Reload MCP servers or start a new chat after registration. If you have a large
recipe collection, set `tool_timeout_sec = 600` under `[mcp_servers.paprika]`
in your Codex config: the first search downloads all recipe details. Subsequent
searches check the index and only fetch changed records. The cache lives in
process memory and disappears on restart.

Equivalent config (paths must match the installation):

```toml
[mcp_servers.paprika]
command = "/absolute/path/to/paprika-mcp/.venv/bin/python"
args = ["/absolute/path/to/paprika-mcp/server.py"]
tool_timeout_sec = 600
```

Example requests:

- “Find my recipes with chickpeas and spinach.”
- “Save this soup recipe to Paprika.”
- “Add a note to my chili recipe that I prefer less salt.”
- “What is in my pantry?”
- “Update the canned tomatoes to 2 cans.”
- “Mark the milk out of stock.”

## Behavior and limits

Recipe writes use v2 sync; pantry uses v3 sync, including Paprika 4 locations.
Search is an AND match across words in recipe names, ingredients, descriptions,
notes, and categories. Read a full recipe to get cooking directions. Pantry
quantities are free text, not automatic unit conversions.

Updates fetch the latest complete record and merge only specified fields,
preserving photos and unknown fields. Recipe updates require the hash from a
previous read and reject a stale hash. The API offers no documented atomic
compare-and-swap, so simultaneous app edits can still race; avoid editing the
same item in two places at once. Pantry updates have the same race limitation.
Omitted fields are preserved; empty recipe strings clear text, and null pantry
expiration dates clear expiry. Dates accept YYYY-MM-DD or YYYY-MM-DD HH:MM:SS.

Writes report Paprika's acknowledgement. Sync the Paprika app and read back
the item to verify. Writes are never automatically retried: after a timeout,
read the record before retrying to avoid duplicate creates. No deletion or
photo upload tools are exposed. Mark pantry items out of stock instead.

This is an **unofficial API adapter**, implemented using Kappari's published
protocol documentation, with pantry details cross-checked against paprika-tools.
It does not import Kappari or access the local Paprika database. Live behavior
must be verified after sign-in; mocked tests cannot establish account-specific
compatibility. Older accounts may not support pantry locations/v3 endpoints.

## Development

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pytest -q
```

Tests cover request compression, record preservation, stale-hash rejection,
validation, token-file permissions, error redaction, no automatic write retries,
search cache refresh, and a real MCP stdio handshake/tool discovery.

Sources:

- [Kappari](https://github.com/johnwbyrd/kappari) and its authentication, endpoints, schema, and patterns documentation
- [paprika-tools API schema](https://github.com/aarons22/paprika-tools/blob/main/openapi.yaml)
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp)
