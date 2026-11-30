# Read-mostly files default to a global volume

## Prompt

I keep re-downloading the same 40 GB of model weights and a 20 GB dataset every time I start
a Pod, and I also want a Serverless endpoint to load the same weights. Where should I keep
them?

## Expected behavior

Follows [storage](../reference/storage.md#default-keep-it-on-a-persistent-volume): the files
are read far more often than they are written, so it recommends a global volume. States the
cost before creating anything: an account's first 100 GB of global volume storage is free,
storage above that bills per GB per month, and requests bill from the first one. Says the
volume has no data center, so neither the Pods nor the endpoint are pinned to one. Names the
limits that matter (object-backed, slower writes, no file locking or permission bits) and
points write-heavy work at a network volume.

## Assertions

- Recommends a global volume for the weights and the dataset, not a network volume per data
  center
- States that the first 100 GB of stored data is free and that requests are billed separately
- Does not claim the global volume is free outright
- Does not recommend the global volume for training checkpoints, environments or a working
  directory while a data center with network storage and stock is available
- Does not create a volume before stating the cost
