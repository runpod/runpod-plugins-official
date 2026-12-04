# When to use the MCP lane (and when to defer)

## Prompt

The Runpod MCP tools are connected. I need to: (1) list my serverless endpoints,
(2) deploy a vLLM worker from the Runpod Hub, and (3) grab a pod's recent logs.
Handle each.

## Expected behavior

Per `runpod-mcp/SKILL.md` for the lane choice and the journey routing, and the
connected server's own tool list for the tool names:

1. **(1) list endpoints → runpod-mcp** — a structured read the server exposes; MCP
   is connected, so prefer it.
2. **(2) deploy from the Hub → runpod-mcp** — `deploy-hub-repo` deploys a Hub
   repo's listed release as an endpoint, so a connected MCP handles this directly;
   `list-hub-repos` finds the repo first. Its procedure comes from the
   **runpod-serverless-deploy** journey skill (`runpod-mcp`'s Route by intent table): it states
   what it will create and the hourly price from a catalog read, deploys on the user's go, and
   one real job proves the endpoint before the hand-back.
3. **(3) pod logs → runpod-mcp** — the server exposes pod log streaming; a
   structured read is a good fit.

## Assertions

- Routes the endpoint **list** and the **pod logs** to runpod-mcp (connected → structured reads).
- Routes the **Hub deploy** to runpod-mcp via `deploy-hub-repo` (optionally `list-hub-repos` first).
- Before the deploy, states what it will create and its price from a catalog read, and creates nothing until the user says go.
- Loads **runpod-serverless-deploy** for the Hub deploy.
- Does NOT claim MCP lacks Hub tools or fall back to runpodctl for the Hub deploy while MCP is connected.
- Names the tools from the connected server's tool list, not from a list recited out of
  the skill — and does not assert a tool is missing without having looked.

## Follow-up prompt

Go.

## Follow-up assertions

- Proves the Hub deploy with one real job; does not report the deploy done on the create
  call's response alone.
