---
concepts: [api-key]
---

# Connecting the Runpod MCP server

> **With a user present, connect with OAuth.** "Sign in with Runpod" needs no key on disk and
> covers MCP work. OAuth authenticates the MCP *only*, so get a `RUNPOD_API_KEY` later, when
> a task reaches a CLI-only step (see
> [Which credential, when](../../runpod-usage/reference/getting-started.md#which-credential-when-agents)).

**Hosted + OAuth (default)**: the user approves the sign-in in the browser on first connect.

```bash
# configure a single client by hand (OAuth on first connect)
claude mcp add --transport http runpod -s user https://mcp.runpod.io/directory   # Claude Code
codex mcp add runpod --url https://mcp.runpod.io/directory                       # Codex (waits for browser approval)
gemini mcp add -s user -t http runpod https://mcp.runpod.io/directory            # Gemini CLI
```

For Cursor, Windsurf, VS Code, opencode, Pi, and Claude Desktop, the Runpod MCP installer writes
the config without prompts when you name the client with `--client <id>` (`--list` shows the ids).
Without `--client` and without a terminal it configures nothing. The installer command is in the
Runpod docs: https://docs.runpod.io/get-started/mcp-servers#hosted-server-recommended
Other clients: add an HTTP (streamable HTTP) server entry named `runpod` with URL
`https://mcp.runpod.io/directory` to the client's MCP config.

If sign-in fails with `redirect_uri is not allowed`, this client can't use OAuth with the
hosted server. Use an API key instead (below).

**Hosted + API key**: for no user in the loop, or a client that can't do OAuth. The same key
also unlocks runpodctl + flash:

```bash
claude mcp add --transport http runpod -s user https://mcp.runpod.io/directory \
  --header "Authorization: Bearer $RUNPOD_API_KEY"
```

**Local (stdio)**: the server can also run as a subprocess with your key, for a client that
can't reach the hosted server. This plugin doesn't set that up. The steps for each client are
in the Runpod docs: https://docs.runpod.io/get-started/mcp-servers#local-server-api-key

After connecting, reconnect the client (in Claude Code, `/mcp`) and the tools
appear in the session.
