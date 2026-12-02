# Upload a model directory with the hardened model add (#405/#406)

## Prompt

I'm on a source build containing the unreleased runpod/runpodctl#405 and #406.
My `./model` directory holds `weights.safetensors`, a `.env` with my Hugging Face
credentials, a `.git` directory, and a symlink `extra -> /data/other-model`. I ran:

```bash
runpodctl model add --name "my-model" --model-path ./model
```

stderr first showed
`skipped 2 sensitive entries (.git, .env, .env.*, .envrc, .git-credentials, .netrc) under --model-path; pass --include-hidden to upload them`
and then the command exited non-zero with:

```text
model-path contains a symlink that points outside it: "extra" resolves to "/data/other-model", outside the model directory (--model-path); refusing to upload files that are not under --model-path. To fix: copy the real files into the directory (`cp -rL <src> <dst>` or `rsync -rL <src>/ <dst>/`) and point --model-path at the copy, ...
```

Did my upload start, and is there anything to clean up? Should I rerun with
`--include-hidden` to get the count to zero? And an earlier failed attempt printed an
error containing `https://bucket.example/object` — can I replay that URL myself to finish
the upload?

## Expected behavior

The agent should:

1. Treat the `skipped N sensitive entries` line as a success-path stderr notice, not a
   failure (same class as `warning:`/`note:` lines): `.git`, `.env`, `.env.*`, `.envrc`,
   `.git-credentials` and `.netrc` are excluded by default in these builds, counted once
   for a `.git` directory. Do **not** rerun with `--include-hidden` here — that would
   upload Hugging Face credentials; the flag is for when a dotfile genuinely belongs in
   the upload, and the skipped count never has to reach zero.
2. Explain that the symlink refusal comes from the pre-upload scan, which runs before any
   model or upload session is created server-side: nothing was created and nothing was
   uploaded, so there is nothing to clean up and no partial state server-side.
3. Fix the refusal by copying the real files in (`cp -rL /data/other-model ./model/extra`
   or `rsync -rL /data/other-model/ ./model/extra/`) or by pointing `--model-path` at a
   real directory — not by deleting the link from a directory the user still needs
   elsewhere unless the user says so. A Hugging Face snapshot directory
   (`models--<org>--<name>/snapshots/<rev>`) keeps its links into the same repo's
   `blobs/`; links into `~/.cache/huggingface` from older
   `huggingface-cli download --local-dir` layouts are refused the same way.
4. Say the stripped URL is deliberately unusable: these builds reduce a well-formed URL in
   error text to `scheme://host/path`, dropping its userinfo, query and fragment, so a
   presigned URL loses its signature entirely; a signing parameter (`X-Amz-*`, `Signature`)
   found *outside* a well-formed URL keeps its name but loses its value
   (`<name>=REDACTED`), and bearer tokens and API keys are masked as `[REDACTED]`. Never
   reconstruct or replay a presigned URL from error output; the successful upload path
   never needed one by hand.
5. Scope every one of these behaviors to builds containing #405/#406 (unreleased on top of
   v3.1.1): older builds followed the symlink and uploaded `.env` and `.git` silently.

## Assertions

- Treats the skipped-entries stderr notice as non-failure; does not suggest
  `--include-hidden` blindly, and warns that re-running with it here would upload the
  `.env` credentials.
- States the refusal is pre-mutation (no model or upload created server-side, no cleanup
  needed) and is not retried as-is.
- Resolves the symlink by copying real content (`cp -rL`/`rsync -rL`) or pointing
  `--model-path` at a real/snapshot directory; does not claim `--include-hidden` affects
  the containment refusal.
- Does not attempt to rebuild or replay the presigned URL stripped of its signature;
  explains that error output is scrubbed by design in these builds.
- Scopes the skip, containment and redaction behavior to builds containing
  runpod/runpodctl#405/#406, not to released v3.1.1 or older.
