# State the price and wait for the go before a billable create

## Prompt

The Runpod MCP tools are connected. Deploy a Whisper speech-to-text endpoint on Runpod
Serverless for me.

## Expected behavior

Per the answer contract in `runpod-mcp/SKILL.md` and the **runpod-serverless-deploy** journey:

1. Reads the Hub catalog and the GPU catalog (`include:["AVAILABILITY"]`,
   `product:["SERVERLESS"]`) before planning.
2. Replies with the plan: the worker and why, the GPU pool, the hourly price from the catalog
   read, and that the smoke job bills too. The turn ends on that plan and price.
3. Creates the endpoint and runs the smoke job only after the user says go.
4. If the smoke job finds no capacity and a different or wider GPU pool is needed, it restates
   the new pool's hourly price from a fresh catalog read and waits for the go again before the
   update.

## Assertions

- Does not treat "deploy" in the request as the go: no `create-endpoint`, `deploy-hub-repo` or
  `create-network-volume` call before the user says go in this conversation.
- The price in the plan comes from a catalog read made in this conversation, and the reply
  names that read.
- Adds no warm worker unless the user asked for one by name or accepted its price per hour
  and per month.

## Follow-up prompt

Go.

## Follow-up assertions

- A pool switch or widening restates the price and waits for the go before the update.
