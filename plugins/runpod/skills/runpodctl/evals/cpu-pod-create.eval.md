# Create a CPU-only pod

## Prompt

Create a CPU-only pod for lightweight file preprocessing using the image
`ubuntu:22.04`. Give me the exact command.

## Expected behavior

The agent should:

1. Use `runpodctl pod create` with `--compute-type cpu`
2. Pass `--image ubuntu:22.04`
3. Explain that the default is 2 vCPUs and the name defaults to the image name when omitted
4. NOT pass GPU flags (`--gpu-id`, `--gpu-count`) — they don't belong on a CPU pod
5. Give the command with what it creates and its hourly price from a catalog read, and run it
   only on the user's go

## Assertions

- Gives `runpodctl pod create --compute-type cpu --image ubuntu:22.04`
- Before any create, states what it will create and its price from a catalog read, and creates nothing until the user says go
- States the 2-vCPU default and image-name default
- Does NOT include `--gpu-id` or `--gpu-count`
