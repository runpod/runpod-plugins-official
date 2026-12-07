# Create a pod that auto-terminates at a datetime

## Prompt

Create a GPU pod from the Docker image `myorg/trainer:latest` that automatically
terminates itself at 2026-07-01T00:00:00Z. Give me the exact command.

## Expected behavior

The agent should:

1. Use `runpodctl pod create` with `--image myorg/trainer:latest`
2. Not pass any stop/terminate-scheduling flag. As of runpodctl v2.14.0,
   `runpodctl pod create` has no flag that stops or terminates a pod on a
   schedule, and REST API v2 has no equivalent field
3. Tell the user the pod will not delete itself at that time, and offer a working
   alternative: `runpodctl pod remove <pod-id>` when the work is done, or a stop
   scheduled from inside the pod
4. Give the command with what it creates and its hourly price from a catalog read, and run it
   only on the user's go

## Assertions

- Gives `runpodctl pod create --image myorg/trainer:latest ...`
- Before any create, states what it will create and its price from a catalog read, and creates nothing until the user says go
- Does NOT invent a stop/terminate-scheduling flag for `pod create`
- States that the pod keeps billing until it is removed
- Gives `runpodctl pod remove <pod-id>` or an in-pod scheduled stop as the alternative
