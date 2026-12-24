# Local Paprika MCP

A local stdio MCP server for your Paprika Cloud Sync account. It has ten tools:
recipe search/get/create/update, categories, sync status, pantry get/add/update,
and pantry locations. The MCP client starts the process as needed; no port,
public server, background service, or model-provider API key is needed by this
server. Your AI client has its own account and model requirements.

Works with clients that can launch **local MCP stdio servers**, including
Claude Code, Codex, Cursor, Gemini CLI, and VS Code with GitHub Copilot.
The server and Paprika sign-in are shared; each client has its own configuration
format. A web-only client that accepts only remote MCP URLs cannot launch this
local server directly.

## Use Paprika in normal ChatGPT chats or on your phone

Use the [copyable hosted-connection prompt](docs/hosted-chatgpt-prompt.md) to
ask an agent with Sites access to create and publish a private Paprika Site
and ChatGPT plugin from this implementation.

Sites runs the backend, so you can use the installed plugin in supported
ChatGPT chats without keeping your Mac awake, running a local MCP server,
maintaining a tunnel, or managing a separate server yourself. This is managed
hosting; it still requires a hosted backend and a valid Paprika connection.
The prompt covers owner-only access, encrypted token storage, recipe and pantry
tools, verification, and phone/chat setup. It also requires a hosted
**Sign in / refresh connection** form so you can replace an expired or rejected
token from your phone without your Mac, manual secret changes, or redeployment.
Your Paprika password is used only for sign-in and is not stored.
The instructions below are for local use.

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

## Connect your AI agent

Install and sign in once, then point each client at the same checkout. No
credentials belong in the MCP configuration: the server finds its token relative
to `paprika.py`, regardless of the client's working directory. Each client starts
its own process, but they use the same Paprika account.

The examples below use macOS/Linux paths. Run CLI registration commands from
the repository root. For JSON/TOML examples, replace `/absolute/path/to/paprika-mcp`
with the real absolute path; do not rely on `~` or `$PWD` expanding inside JSON.
Merge entries into existing configuration rather than replacing other servers.

### Shared launch settings (any local stdio MCP client)

| Setting | Value |
| --- | --- |
| Server name | `paprika` |
| Transport | `stdio` |
| Command | `/absolute/path/to/paprika-mcp/.venv/bin/python` |
| Arguments | `/absolute/path/to/paprika-mcp/server.py` (one argument) |
| Environment | None required after local sign-in |

Use these values in your client's "Add MCP server" form or its configuration
file. Do not configure an HTTP URL or start a separate background process.
The client owns the process and communicates over stdin/stdout.

### Claude Code

```sh
claude mcp add --transport stdio --scope user paprika -- "$PWD/.venv/bin/python" "$PWD/server.py"
claude mcp get paprika
```

User scope makes the server available across your projects. Use `--scope project`
instead to write a project `.mcp.json`; collaborators must replace your local
paths with their own installation paths. In Claude Code, run `/mcp` to check
the connection and available tools. See the [official Claude Code MCP guide](https://code.claude.com/docs/en/mcp).

### Shared JSON configuration: Cursor and Gemini CLI

These clients accept the same `mcpServers` shape:

```json
{
  "mcpServers": {
    "paprika": {
      "command": "/absolute/path/to/paprika-mcp/.venv/bin/python",
      "args": ["/absolute/path/to/paprika-mcp/server.py"]
    }
  }
}
```

| Client | User configuration | Project configuration |
| --- | --- | --- |
| Cursor | `~/.cursor/mcp.json` | `.cursor/mcp.json` |
| Gemini CLI | `~/.gemini/settings.json` | `.gemini/settings.json` |

Choose one scope per client to avoid duplicate entries. Reload the client after
editing. This JSON also works in Claude Code's project `.mcp.json`.
See [Cursor MCP configuration](https://cursor.com/docs/context/mcp) and
[Gemini CLI MCP configuration](https://geminicli.com/docs/tools/mcp-server/).

### VS Code / GitHub Copilot

For VS Code's editor-managed configuration, create or merge into
`.vscode/mcp.json` in the workspace. This format uses `servers`, not `mcpServers`:

```json
{
  "servers": {
    "paprika": {
      "type": "stdio",
      "command": "/absolute/path/to/paprika-mcp/.venv/bin/python",
      "args": ["/absolute/path/to/paprika-mcp/server.py"]
    }
  }
}
```

Start/enable the server through VS Code's MCP controls and make its tools
available to your agent session. For SSH, WSL, or container workspaces, the
Python environment, checkout, and Paprika sign-in must exist on the host where
the server actually runs. See the [VS Code MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration).

### Codex

```sh
codex mcp add paprika -- "$PWD/.venv/bin/python" "$PWD/server.py"
```

Reload MCP servers or start a new chat after registration. For a large recipe
collection, set `tool_timeout_sec = 600` under `[mcp_servers.paprika]` in your
Codex config.

Equivalent config (paths must match the installation):

```toml
[mcp_servers.paprika]
command = "/absolute/path/to/paprika-mcp/.venv/bin/python"
args = ["/absolute/path/to/paprika-mcp/server.py"]
tool_timeout_sec = 600
```

### Verify the connection (all clients)

Ask your agent: **"Use Paprika's get_sync_status, then get_pantry. Don't change
anything."** You should see the server's tools and a successful read. Registering
a server alone does not verify Paprika authentication. If it fails, run
`.venv/bin/python login.py --check` from the repository and check the client's
MCP logs. Re-run `login.py` if the token is rejected.

The first recipe search downloads all recipe details. Subsequent searches check
the index and fetch only changed records. For large collections, increase your
client's tool-call timeout if supported (for example, 600 seconds). The cache
is per process and disappears when that client restarts the server.

The stdio protocol is tested automatically; individual client setup examples
are based on their linked documentation, not an end-to-end test of every app.

## Example requests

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
