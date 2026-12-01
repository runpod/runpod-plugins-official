# runpodctl — output format, error codes, env vars

Everything an agent needs to parse runpodctl's output and decide what to do with a
failure. The 80% rule is in [SKILL.md](../SKILL.md#output--errors); this file is the
full surface.

**Version floor: runpodctl ≥ v2.8.0.** The coded error shape, the serverless `urls` object
and GPU pricing/per-DC availability all arrived in v2.8.0.

Older binaries (≤ v2.7.3) did **not** print plaintext — they printed
`{"error":"<message>"}` on stderr with no `code` and no `status`, and the message was
interpolated unescaped, so a message containing a quote produced malformed JSON. They also
dumped usage text after runtime errors. So the pre-v2.8.0 failure mode is *valid-looking
JSON with the field you're branching on missing* — **gate on `code` being present**, not on
whether stderr parses as JSON. `runpodctl version` is a weak gate: it prints plaintext, and
a binary built from source reports a placeholder version regardless of the code it contains.

## Output format

JSON is the **default** — the CLI is built for agent consumption, and data goes to
**stdout**.

```bash
runpodctl pod list                    # json (default)
runpodctl pod list --output=yaml      # yaml — the only alternative
```

**There is no table format** — `json` and `yaml` are the only values. As of **v2.10.0** an
unrecognized value is a hard error before any API call, and matching is
**case-insensitive**:

```jsonc
// runpodctl gpu list --output=table   (v2.10.0+)
{"error":"invalid --output \"table\": supported formats are json and yaml","code":"usage_error"}
// exit 1, usage text on stderr
```

```bash
runpodctl gpu list --output=YAML      # v2.10.0+: real YAML (case is ignored)
```

⚠️ **This inverted in v2.10.0, so a handler has to know which binary it is on.** Through
**v2.9.0** the flag was matched *case-sensitively* and anything unrecognized fell back to
JSON **silently** — `--output=table` and `--output=YAML` both returned JSON, and the only
safe advice was "pass lowercase `yaml` or don't pass the flag". That silence is how a table
format the CLI never had ended up documented in the first place. On v2.10.0+ the same
`--output=table` exits **1** with `usage_error`, so code that passed a defensive
`--output=json` is fine but code passing anything else now fails loudly instead of
degrading.

(The legacy `get pod` / `get cloud` commands print a human table on stdout and ignore
`--output` entirely — see [plaintext gaps](#plaintext-gaps).) Some commands print a human table on stdout regardless — the legacy
`get pod`/`get cloud` paths do — so a table on stdout is a signal you're on a legacy
command, not a format you asked for.

## Error format

Errors go to **stderr** as a single flat JSON object, and the exit code is
**non-zero**, so stdout parses as data.

```jsonc
{"error":"failed to get endpoint: endpoint not found","code":"not_found","status":404}
```

| field | notes |
| --- | --- |
| `error` | human-readable message, unwrapped on the REST path. A GraphQL HTTP failure whose body has no extractable message falls back to the **raw body**, which can itself be JSON — so never parse this field, either way. In builds with [runpod/runpodctl#406](https://github.com/runpod/runpodctl/pull/406) (unreleased) the fallback is a redacted excerpt capped at 4 KiB, marked `... (truncated)`; see [error-body excerpts and redaction](#plain-http-refusal-and-redirect-refusal-406) |
| `code` | stable, lowercase, present on every JSON error (see [plaintext gaps](#plaintext-gaps)) |
| `status` | HTTP status — only when the failure arrived on a **non-2xx** response (REST *or* GraphQL) |
| `id` | **v2.9.0+**, only on a failure that left a **created, billing resource** behind — a `create --wait` that timed out or was interrupted. Read it instead of regexing the message: it is the id you need to clean up |

**Branch on `code`, never on `status` or the message text.** `status` is absent whenever
the API answered HTTP 200 with empty data, which is how GraphQL reports a missing
resource — so `if (status === 404)` misses every GraphQL not-found:

```jsonc
// serverless get <missing> — REST, so a status is available
{"error":"failed to get endpoint: endpoint not found","code":"not_found","status":404}
// template get <missing> — GraphQL answered 200/null, so there is no wire status
{"error":"failed to get template: template not found: bogus-template-id","code":"not_found"}
```

`code` is both: a typed code (from the API or from the error itself) wins, and the
output sink fills in a fallback when there isn't one — so local validation and transport
failures carry a code too, not just API responses.

**`timeout` is the one documented exception**, because two outcomes share it and only the
message separates them (see the [codes table](#codes)). A handler that reads only `code` is
still correct: treat `timeout` as never-retry and poll instead. Reading the message can
upgrade that to "safe to retry" for the single-API-call case, but skipping it costs you
nothing except an unnecessary poll — whereas retrying on the wrong one buys a second job.

### Codes

| code | meaning |
| --- | --- |
| `usage_error` | unknown command, unknown flag, bad/wrong-count args, or a **cobra-required** flag left out. Usage text prints after the JSON |
| `not_found` | the **API** does not have the resource. During a `create --wait` it can also mean one that *was* created has gone, or never became visible — so check for an `id` field before concluding nothing exists |
| `bad_request` (400) `unauthorized` (401) `forbidden` (403) `conflict` (409) `rate_limited` (429) `server_error` (5xx) `api_error` | derived from the REST status |
| `graphql_error` | a GraphQL call failed: an `errors` array in a 200 body, **or** a non-2xx response from the GraphQL endpoint (that form also carries `status`) |
| `no_credentials` | no API key configured at all — set `RUNPOD_API_KEY` or run `runpodctl doctor`. For `network-volume upload`/`download`: no S3 API keys (`RUNPOD_S3_ACCESS_KEY` / `RUNPOD_S3_SECRET_KEY`), or no API key for the data-center lookup, which runs first unless `--data-center-id` is passed; the message names which |
| `network_error` | the API could not be reached at all — DNS, connection refused, TLS, timeout |
| `cli_error` | anything else local: config, environment, and validation the command does itself |
| `timeout` | **v2.9.0+.** The CLI stopped waiting — two outcomes sharing one code, told apart by the message. If it names a `serverless status` command, the **job is still running server-side**: poll it, never re-invoke (that buys a second job). Otherwise a single API call ran out of time and nothing is running, so a retry is fine |
| `job_failed` | **v2.9.0+.** A serverless job reached a terminal status other than `COMPLETED` (`FAILED`/`CANCELLED`/`TIMED_OUT`). The request itself succeeded — the job payload, including the worker's own `error`, is still on **stdout** |
| `wait_timeout` `wait_interrupted` | **v2.9.0+.** A `create --wait` gave up (budget) or was cancelled (ctrl-c / SIGTERM). The resource **was created and still bills**; its id is in the `id` field above |
| `transfer_incomplete` | **v3.1.0+.** A `network-volume upload`/`download` stopped partway: ctrl-c, a network failure or 429/5xx that outlasted its own retries, or a file that changed mid-transfer. Rerun the **same command**: it skips finished files and continues partial ones. Failures a rerun would hit again keep their own code and don't resume: `not_found` (missing path), `unauthorized`/`forbidden`/`bad_request` (with `status`), `volume_full`, `usage_error` (bad path, data center without the S3 API), `cli_error` (local disk errors, names that would collide on disk) |
| `volume_full` | **v3.1.0+.** A `network-volume upload` filled the volume (S3 `403 QuotaExceeded`, with `status`). Parts of an unfinished multipart upload count toward its size. Grow it with `network-volume update <volume-id> --size <gb>`, then rerun the same command: it resumes |

Treat this as **the set the CLI generates, not an exhaustive list** — an explicit code
from the API is passed through lowercased, so a code outside the table can arrive from
the server. **Give your handler a default branch that treats an unknown code as fatal**
and surfaces `error` verbatim; never fall through to a retry.

### What to retry

**The API commands have no internal retry** — they never back off for you, so whatever
your wrapper does is all that happens. The exception is `network-volume upload`/`download`
(v3.1.0+), which retry throttling, 5xx (including the 524 Runpod's proxy returns) and
dropped connections themselves, up to 10 attempts, before giving up with
`transfer_incomplete`.

- **Retry with backoff:** `network_error`, `rate_limited`, `server_error` (and `api_error`
  when `status` is 5xx). Exception: a `network_error` that names `rest.runpod.io` is a
  [REST v1 call](#rest-v1-urls), which a retry cannot fix. A transient `graphql_error` is possible too but indistinguishable
  from a permanent one, so cap those attempts tightly.
- **Never retry:** `usage_error`, `cli_error`, `bad_request`, `not_found`, `conflict`,
  `no_credentials`, `unauthorized`, `forbidden`, `job_failed` (the job ran and failed —
  re-running is a new job, not a retry).
- **Rerun the same command:** `transfer_incomplete`. The transfer already retried; the rerun
  resumes it, skipping finished files and reusing finished parts. `volume_full` is the same
  after a fix: grow the volume, then rerun.
- **Never retry the *command*, but do follow up:** `timeout` and
  `wait_timeout`/`wait_interrupted` all mean work or a resource outlived the CLI. Re-running
  the same command creates a **second** job or a **second** billed resource. Poll instead
  (`serverless status`, `pod get`), or clean up using the `id` field. The one exception is a
  `timeout` whose message does **not** name a follow-up command: that was a single API call
  timing out with nothing left running, so it is safe to retry.

Two invariants make that safe to encode:

- **`not_found` always means server-side.** A bad *local* path (say a mistyped
  `--model-path`) is `cli_error`, so `not_found` never means "you typed a path wrong".
- **`network_error` is the only code the CLI assigns to mean "couldn't reach the API"**,
  detected structurally. Deliberately *not* `network_error`: a malformed `RUNPOD_API_URL`
  is `cli_error`, so a retry loop never fires for something a retry cannot fix. A local wait
  loop timing out used to land here too — as of **v2.9.0** `model add --wait-for-hash`
  reports `timeout` instead of `cli_error` (same exit code, same message text), so a handler
  switching on `code` needs that branch.

### Auth failures are two different codes

`no_credentials` means **no key is configured** (for `network-volume upload`/`download`,
no S3 API keys, or no API key for the data-center lookup unless `--data-center-id` is
passed; the message names which. The S3 API rejecting keys that are set is
`unauthorized`/`forbidden`). A key that is present but wrong, expired
or revoked is `unauthorized` (401), and one lacking access to the resource is `forbidden`
(403):

```jsonc
// RUNPOD_API_KEY=rpa_bogus… pod list
{"error":"api request failed with status 401","code":"unauthorized","status":401}
```

Don't collapse these — re-prompting for a "missing" key when the real problem is a
revoked one sends an agent in a circle.

### Invocation mistakes split across two codes

`usage_error` covers what cobra validates: unknown command/flag, wrong arg count, and
missing `MarkFlagRequired` flags. Validation a command performs itself lands in
`cli_error`, even though it's just as much an invocation mistake:

```jsonc
// ssh remove-key with neither --name nor --fingerprint
{"error":"either --fingerprint or --name must be provided","code":"cli_error"}
```

So `cli_error` is a mixed bucket — "your invocation was wrong" *and* "your local
environment is wrong". Read `error` to tell them apart; don't retry either.

### Missing API key

The JSON-covered commands all report `no_credentials` — `pod` (`list`/`get`/`create`),
`template create`/`update`, every `ssh` subcommand, `model *`:

```jsonc
{"error":"api key not found. get your key at https://www.runpod.io/console/user/settings then: export RUNPOD_API_KEY=your-key OR run: runpodctl doctor","code":"no_credentials"}
```

```jsonc
{"error":"unknown flag: --nope","code":"usage_error"}
```

Usage text follows the JSON on stderr — and, unlike older builds, a *runtime* error no
longer dumps usage text after it.

### Exit codes, and what else is on stderr

Every failure on the JSON path exits non-zero (`model` and `update` used to print an error
and exit **0**; they don't anymore). The exceptions are in
[plaintext gaps](#plaintext-gaps) below.

**Non-empty stderr is not a failure signal.** Deprecation notices (`warning: 'runpodctl
get pod' is deprecated…`), `pod create` advisories (`note: …`) and config-migration lines
all go to stderr on successful runs. Gate on the exit code first, then parse stderr.

### Plaintext gaps

The JSON error shape covers `pod`, `serverless`, `template`, `volume`, `registry`,
`gpu`, `datacenter`, `billing`, `user`, `model`, `ssh`, `send`, `receive`, `hub` and
`update` — including every GraphQL call site (a GraphQL failure is `graphql_error`, or
`not_found` for the nil-data lookups). These surfaces still print plaintext and carry
no `code`:

| surface | shape |
| --- | --- |
| legacy `get`/`create`/`remove`/`start`/`stop pod`, `create`/`remove pods`, `get cloud` | `Error: <msg>` on stderr, exit 1 — including the missing-key case, which carries the same message as `no_credentials` but no JSON and no `code`. Success prints a human **table** on stdout, not JSON |
| `exec` (hidden, deprecated) | **v2.10.0+:** joined the JSON error shape — flat JSON with a `code` on stderr and a **non-zero** exit. Through v2.9.0 it printed the error as plaintext and still exited **0**, so a caller that trusted the exit code saw a silent success. Either way: progress on **stdout**, and it polls up to **5 minutes** for the pod's SSH info before giving up |
| `project` (hidden) | **Released versions through v3.0.1:** runtime errors print to **stdout** and exit **0**; inspect the output. **Builds containing unreleased [runpod/runpodctl#382](https://github.com/runpod/runpodctl/pull/382):** plain-text Runpod SDK notice on **stderr**, empty stdout, exit **1**; treat the notice as fatal and do not retry |

#### Project Runpod SDK notice

Use the [Runpod SDK](https://github.com/runpod/runpod-python) for serverless
development regardless of CLI version.

**Build scope:** the notice contract applies to builds containing
[runpod/runpodctl#382](https://github.com/runpod/runpodctl/pull/382), which is
unreleased. The latest published release is **v3.0.1**. Check `runpodctl version`;
released versions through v3.0.1 print `project` runtime errors to **stdout** and
exit **0**, so a zero exit status does not establish success. For source or custom
builds, verify the build's commit before assuming the notice contract: their
version string can match a released version, including v3.0.1.

In builds containing #382, `runpodctl project ...` invocations reach the hidden
catch-all, including `new`, `start`, `deploy`, `build`, the `create`/`dev` aliases, unknown
subcommands and flags. Supported help forms include `runpodctl project --help`,
`runpodctl project deploy --help`, `runpodctl help project`,
`runpodctl help project deploy`, `runpodctl -h project`,
`runpodctl --help project` and `runpodctl --help project deploy`.
Each exits **1** with empty stdout and exactly this plain-text stderr, including
the final newline:

```text
The "project" command has been removed.

Use the Runpod SDK for serverless development workflows:
  https://github.com/runpod/runpod-python
```

Surface the notice verbatim without requiring a JSON `code`, and treat the failure
as fatal. Use the [Runpod SDK](https://github.com/runpod/runpod-python) for serverless development.

### Parsing `ssh info`

`ssh info` has three shapes, and only one of them is an error:

| situation | output |
| --- | --- |
| connectable | `{"id","name","ssh_command","ip","port","ssh_key":{…}}` on stdout, exit 0 — note **snake_case**, unlike the camelCase everywhere else in the CLI. A `"setup":"runpodctl doctor"` key appears when the local key needs fixing |
| pod exists, not connectable | `{"error":"pod not ready: <reason>","id":…,"name":…,"status":…}` on **stdout**, exit **0**, no `code`. Here `status` is the pod's desired status, *not* an HTTP status. **v2.9.0+** appends a reason when it has one (image still pulling, port 22 not published, pod stopped, …) and falls back to the bare `"pod not ready"` when it doesn't — so an exact-match `=== "pod not ready"` started failing intermittently on that release; a prefix match did not |
| no such pod | `{"error":"pod 'x' not found","code":"not_found"}` on stderr, exit 1 |

So: check the exit code, then check for an `error` key even on stdout.

"Not ready" fires whenever the pod has no **public port 22**, which is not the same thing
as "still booting". A `ubuntu:22.04` CPU pod created through the earlier v1 path stayed at
`status: RUNNING` without SSH for ~70 s; that path could not request Runpod-managed SSH.
The current API v2 CPU create path requests managed SSH when SSH is enabled. So **bound
any SSH readiness loop** and don't treat `RUNNING` alone as proof that SSH is ready.

Two v2.9.0 changes make this easier to get right: `pod create --wait` does the bounded
readiness loop for you (and proves an ssh *banner*, not just a published port), and
`runtimeStatus` on `pod get`/`pod list` distinguishes `initializing` from `running` so you
no longer have to infer it from `desiredStatus`. Also **v2.9.0+**: a **stopped** pod no
longer returns an `ssh_command` at all (it used to hand back one built from stale runtime
ports that could never connect), and it drops out of `ssh connect`'s `connections` list,
which is now `[]` rather than `null` when nothing is reachable.

So a parser should tolerate a non-JSON line on stderr from those. Treat the
`project` SDK notice's exit 1 as fatal in builds containing #382. For released
versions through v3.0.1, inspect `project` stdout even on exit 0; `exec` before
v2.10.0 also requires checking its output. Prefer the non-legacy
equivalents: `pod get`/`pod create`/`pod delete`, and `ssh info <pod-id>` + your own `ssh`
invocation instead of `exec`.

## Environment variables

| variable | default | what it sets |
| --- | --- | --- |
| `RUNPOD_API_KEY` | — | API key. Also settable via `runpodctl doctor` or `~/.runpod/config.toml` (`apikey`) |
| `TIMEOUT` | `30s` | per-API-call deadline — **no `RUNPOD_` prefix** (the CLI reads env vars unprefixed, so this one looks nothing like the others). Exceeding it is `code: "timeout"`. Also settable as a top-level `timeout` in `~/.runpod/config.toml` — it must sit **above** any `[section]` header, or it becomes `section.timeout` and is silently ignored. Distinct from `--wait`, which bounds a whole job or readiness wait rather than one call |
| `RUNPOD_API_URL` | `https://api.runpod.io/v2` | REST control plane (config key `restApiUrl`), v3.1.1+. Covers resource reads and writes, catalogs, billing and log streams |
| `RUNPOD_GRAPHQL_URL` | `https://api.runpod.io/graphql` | GraphQL control plane (config key `apiUrl`) |
| `RUNPOD_S3_ACCESS_KEY` / `RUNPOD_S3_SECRET_KEY` | — | S3 API keys for `network-volume upload`/`download` (config keys `s3AccessKey` / `s3SecretKey`). Separate from the API key, which still looks up the volume's data center unless `--data-center-id` is passed |
| `RUNPOD_INVOKE_URL` | `https://api.runpod.ai/v2` | base for the invoke URLs reported by `serverless create`/`get`/`list`/`update` (config key `invokeUrl`) |
| `RUNPOD_ALLOW_INSECURE_API` | off | **#406 (unreleased).** a truthy value (`1`, `true`, …) lets a non-loopback `http://` API URL through, sending the API key unencrypted. The matching switch is the global `--insecure` flag. Without the opt-in such a URL is refused before any request; see below |

Set `RUNPOD_API_URL` to the intended REST base, including `/v2`, when targeting a
different environment. It takes precedence over `restApiUrl` in the config file.

### Plain-http refusal and redirect refusal (#406)

Applies to builds containing [runpod/runpodctl#406](https://github.com/runpod/runpodctl/pull/406)
(unreleased on top of v3.1.1), on the API-key-bearing surfaces that check their URL before
sending: REST v2, both GraphQL clients (`internal/api`'s and the exported `api.Query`), the
log streams (`pod logs`/`serverless logs`), and the model-repo calls (which ride the REST
client). The invoke client (`RUNPOD_INVOKE_URL`) is **not** in this set — it attaches the key
but only refuses redirects, so a non-loopback `http://` invoke URL is not caught by the
plain-http refusal below.

**A non-loopback `http://` API URL is refused** unless the caller opts in with the global
`--insecure` flag or `RUNPOD_ALLOW_INSECURE_API=1`. `https` always passes, and so does
loopback `http` (`localhost` / a `127.0.0.0/8` or `::1` address — the local dev stack),
since the key never leaves the machine there. The refusal is a plain local validation
error, so it lands in `cli_error` and must not be retried:

```jsonc
{"error":"refusing to send the api key over plain http: api url http://<host> is not https; use an https url, or pass --insecure / set RUNPOD_ALLOW_INSECURE_API=1 to allow it","code":"cli_error"}
```

**Redirects are never followed.** Go replays a redirected POST/PATCH/DELETE as a GET and
keeps the `Authorization` header on a same-host redirect, so following one can report a
write as a read or hand the key and body to a different listener. Instead the request
fails, naming the redirect:

- GraphQL path: `graphql endpoint responded with a redirect; refusing to follow it (check the configured api url)`. It arrives wrapped as a Go URL error, so the fallback classifier labels it **`network_error` — it is still not transient**: a redirect means the configured API URL moved or is wrong. Fix the URL; a retry hits the same refusal.
- REST path: `api_error` carrying the 3xx `status`, with message `api redirected (status 307) to "https://<host>/<path>"; redirects are not followed` — the echoed Location is already reduced to `scheme://host/path` (query and userinfo stripped), so don't try to recover the full target from it. The log streams (`pod logs`/`serverless logs`, also a REST surface) are the one variant that omits the Location: their message is `api redirected (status 307); redirects are not followed`.

**Response bodies are bounded.** The CLI buffers at most **32 MiB** of any API response
and fails with `response exceeds 32 MiB limit` rather than silently truncating into
invalid JSON. What it *echoes* of a general API error body is a redacted excerpt capped at
**4 KiB** with a `... (truncated)` marker. Only the `model add` upload path narrows an HTML
storage error page to its `<title>` and first `<h1>`
([command-reference.md](command-reference.md#upload-hardening-405-406)); a general API HTML
error body is echoed as the plain 4 KiB redacted excerpt.

### Credentials and presigned URLs in error text (#405)

Builds containing [runpod/runpodctl#405](https://github.com/runpod/runpodctl/pull/405)
(unreleased) scrub secrets out of error text before it reaches stderr:

- every `http(s)://` URL is reduced to `scheme://host/path` — userinfo, query string and
  fragment are dropped, so a presigned object-storage URL loses its signature;
- a signing parameter found outside a well-formed URL keeps its name but loses its value:
  `X-Amz-Signature`, `X-Amz-Credential`, `X-Amz-Security-Token`, `X-Amz-Algorithm`,
  `X-Amz-Date`, `X-Amz-Expires`, `X-Amz-SignedHeaders`, `X-Goog-Signature`,
  `X-Goog-Credential`, `AWSAccessKeyId` and `Signature` all print as `<name>=REDACTED`;
- bearer tokens, `rpa_…` API keys and the configured API key are masked as `[REDACTED]`;
- an XML storage error echoes only its allowlisted `<Code>` and `<Message>` elements, each
  bounded and redacted; the parser keeps whichever of the two it decoded before a malformed
  token stopped it, so a truncated document still echoes its decoded Code/Message. Every
  other element — `AWSAccessKeyId`, `StringToSign`, `SignatureProvided`, `CanonicalRequest`
  and their namespaced or entity/JSON-escaped spellings included — is dropped. A body from
  which neither allowlisted element decodes (e.g. one carrying only a signing element) is
  withheld entirely as `unrecognized XML error response`.

This matters most for `model add`: its part and completion URLs are presigned bearer
credentials. Never extract a URL from error text and replay it — the copy in the error is
deliberately useless, and the real signature never left the process.

### REST v1 URLs

REST v1 is deprecated and `rest.runpod.io` no longer resolves. A command that still
calls it fails with `network_error`, and `runpodctl doctor` does not detect it:

```json
{"error":"request failed: Get \"https://rest.runpod.io/v1/serverless\": dial tcp: lookup rest.runpod.io: no such host","code":"network_error"}
```

Do not retry. The error has two causes, so check both:

1. **runpodctl older than v3.1.1.** Older builds default to REST v1 for some commands.
   Upgrade, then confirm with `runpodctl version`.
2. **A v1 URL in the settings.** If `RUNPOD_API_URL` or `restApiUrl` holds
   `https://rest.runpod.io/v1`, unset `RUNPOD_API_URL` and delete `restApiUrl` from
   `~/.runpod/config.toml`, or set either one to `https://api.runpod.io/v2`.

**Invoke is a separate service from the control plane.** The REST and GraphQL
overrides do not select the invocation host. Set `RUNPOD_INVOKE_URL` explicitly
when you need a different invocation destination.

## Serverless invoke URLs

`serverless create`/`get`/`list`/`update` return a `urls` object, computed from the
endpoint ID, so a freshly created endpoint is callable without a second lookup:

```jsonc
"urls": {
  "run":     "https://api.runpod.ai/v2/<endpoint-id>/run",
  "runsync": "https://api.runpod.ai/v2/<endpoint-id>/runsync",
  "health":  "https://api.runpod.ai/v2/<endpoint-id>/health"
}
```

`status` isn't in the object; it's `<run url minus /run>/status/<job-id>`.

## GPU pricing and per-data-center availability

`gpu list` reports on-demand price per hour per cloud type plus a per-DC stock
breakdown:

```jsonc
{
  "gpuId": "NVIDIA A100 80GB PCIe",
  "displayName": "A100 PCIe",
  "memoryInGb": 80,
  "secureCloud": true,          "securePricePerHr": 1.39,
  "communityCloud": true,       "communityPricePerHr": 1.19,
  "stockStatus": "Low",         "available": true,
  "dataCenterAvailability": [
    {"dataCenterId": "CA-MTL-3", "stockStatus": "Low"},
    {"dataCenterId": "EU-RO-1",  "stockStatus": "none"}
  ]
}
```

- A price is **explicitly `null`** when that cloud type doesn't offer the GPU, which is
  distinguishable from a real `0`. Read `securePricePerHr`/`communityPricePerHr` rather
  than guessing that a lower tier is cheaper.
- Top-level `stockStatus` is the **best status across data centers** — use
  `dataCenterAvailability[]` as ground truth for *where* a create will actually
  schedule, especially when co-locating with a network volume.
- An unrecognized non-empty status now ranks above absent/`none` instead of tying with it,
  so **`available` no longer reports `false`** for a GPU whose only status is a value the
  CLI doesn't know. It still ranks *below* `Low`, so a known level still wins the top-level
  `stockStatus` — that tradeoff is deliberate, and it's why `dataCenterAvailability[]` is
  the field to read. Casing and surrounding whitespace are normalized now, so they are no
  longer a source of unknown values.
- Two sentinels for one concept: the per-DC breakdown spells an unreported status
  `"none"`, while the top-level field **omits the key** for the same condition. Handle
  both.
- **Stock values are capitalized levels but the sentinel is lowercase** — `"High"`,
  `"Medium"`, `"Low"`, `"none"` in practice. `"unavailable"`, `"out of stock"` and
  `"no stock"` also count as no-stock, and comparison is case-insensitive internally, so
  lowercase before testing and don't write `if s != "none"`.
- **`gpu list` hides no-stock GPUs by default.** Pass `--include-unavailable` when
  targeting one data center, or you may never see a GPU that has stock only there.

Two scoping limits the fields don't express:

- **The prices are pod on-demand rates** (`gpuTypes { securePrice communityPrice }`). They
  are not serverless rates — serverless bills per request-second — so don't present them
  as the cost of an endpoint.
- **`dataCenterAvailability[]` has no cloud-type attribution**, while pricing is split
  secure vs community. "Cheapest option that schedules in DC X" therefore isn't answerable
  from `gpu list` alone; treat it as two separate reads.

And when you act on the choice: pin placement with `--data-center-ids`, or the analysis
doesn't constrain anything. For serverless, `--gpu-id` takes a GPU *type* id and is
translated server-side to a GPU **pool**, so the endpoint may run on more than the one
card you priced (pool vs type ids: [`runpod-usage` gpu-selection](../../runpod-usage/reference/gpu-selection.md)).
