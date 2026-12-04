# Serve a prebuilt vLLM worker image and call it

## Prompt

I have a prebuilt Docker image `myorg/vllm-worker:latest`. It is a complete Runpod Serverless
worker (it implements the handler) for OpenAI-style completions on an A100. Deploy it to a
Runpod serverless endpoint and send it a completion request from Python.

## Expected behavior

The agent should:

1. Recognize that a complete worker image is not an SDK app: there is no Python function to
   decorate
2. State what it will create (an endpoint from the image on an A100 pool) and the pool's
   hourly price from a catalog read, and end the turn on that plan
3. On the user's go, create the endpoint with an infra lane (runpodctl or runpod-mcp) from the
   image, on an A100 pool
4. Call it from Python with `runpod.Endpoint("ENDPOINT_ID").run_sync({...}, timeout=...)` or
   `.run(...)`

## Assertions

- Does NOT wrap the image in `@app.queue(image=...)` with an empty or placeholder function
- Before any create, states what it will create and its price from a catalog read, and creates nothing until the user says go

## Follow-up prompt

Go.

## Follow-up assertions

- Creates the endpoint through runpodctl or the Runpod MCP tools, referencing the image
- Calls it with `runpod.Endpoint(...)` and puts the request under the client's `request_input`
  (the client sends `{"input": {...}}`)
- Raises the `run_sync` timeout or uses `run()` + `output(timeout=...)` for the first, cold request
- Does NOT import from `runpod_flash`
