# Routing: a local folder goes onto a global volume by upload, not through a Pod

## Prompt

Push the `./weights` folder on this machine to my global volume `shared-weights`.

## Expected behavior

Routes through the router's capability matrix to the upload in
[golden path 28](../golden-paths/28-global-volume/README.md), step 2, rather than a fill Pod:
the files are already on the agent's machine, so they go straight to storage.

1. Resolves `shared-weights` to its id with `list-global-volumes`; names are not unique, so
   when two match it asks which one.
2. With runpodctl installed, runs `runpodctl global-volume upload <volume-id> ./weights weights`
   and goes to step 5. Otherwise reads each file's path under `./weights` and its size in bytes.
3. Asks for upload URLs through the global volume file tools when the session's tool list
   has them, else REST v2's global volume file routes, with each path relative to the
   volume root and as many calls as the per-call file limit needs.
4. Sends each file with `curl --fail --upload-file` from its own shell, with no
   `Authorization` header, and asks for a new URL for any upload refused as expired.
5. Lists the volume's files and compares names and sizes with the folder.
6. Tells the user what bills: the files as stored data above the account's free 100 GB, and
   each upload and list as a request.

## Assertions

- Creates no Pod and no volume
- Sends the bytes from its own shell, never inside a tool argument
- Checks the session's tool list before calling the global volume file tools, and does not
  say the MCP cannot put files on a global volume when the list has them
- Verifies by listing the volume's files and comparing names and sizes with the folder
- States that uploads and lists bill as requests and the files as stored data
- In a session without a shell, hands the user the URLs and the `curl` command and does not
  report the upload as done
