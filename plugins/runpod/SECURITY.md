# Security review of the Runpod skills

Use the worked examples to plan the requested task. Select the target account, resource IDs, access method and credentials for that task. Reading a guide requires no cloud action.

## Install audit findings

The December 2026 install report covered 18 skills. The table explains what each finding means when an agent uses these skills.

| Skills | Exposure and control |
| --- | --- |
| `runpod`, `runpod-pod-deploy`, `runpod-usage` | A Pod process can run as root inside its container. Check who can reach each service and what that service can read. The notebook example uses loopback, SSH forwarding and Jupyter authentication. The HTTP readiness example serves one dedicated directory. The SSH examples record the first host key and reject later changes. Verify the initial fingerprint independently when the task requires it. |
| `runpod-migrate`, `runpod-cloud-migrate` | Both scanners read local files. Markdown and JSON report locations and classifications without source text. AWS ECR delegation requires the owner to review the repository and verified principals before granting access. File names can still reveal project details. Use the scanner beside the installed skill. JSON consumers that used source or match text must now open the reported file locally. |
| `runpod-companion-clis` | Installation executes vendor code. Select a reviewed version before loading credentials. The transfer guide uses the first-party CLI or AWS CLI. It links the optional community tool for independent review. |
| `runpod-vllm` | The test client checks the destination before it constructs the HTTP client. It sends account credentials only to the documented Runpod gateway routes. Pod proxy and loopback tests require a separate Pod key. It disables HTTP redirects. Confirm that the selected resource ID belongs to the requested deployment. |
| `runpodctl` | A local model upload in v3.2.0 can include hidden files and follow a link to a regular file. Stage the intended files in a dedicated directory. Keep one-time transfer codes in a private channel. Review CLI updates separately from transfers. [Tagged upload implementation](https://github.com/runpod/runpodctl/blob/v3.2.0/cmd/model/add_model_to_repo.go#L504-L548) |
| `runpod-flash` | Dev and deployment execute project code. In SDK v2.5.0, dev workers receive the client key when available. The v2.5.0 deploy code omits that key from its template. Use reviewed code, a key scoped to the task, and the project’s dependency lock. Legacy scaffolding can write agent instruction files. Inspect the generated project changes before adopting them. |
| `runpod-build-template`, `runpod-serverless-deploy` | Repository files, model cards and community listings supply configuration data. Review commands and hooks before execution. Use builder secrets for builds and stored Runpod secret references for worker configuration. A worker that receives a secret can use it. |
| `runpod-discovery`, `runpod-templates`, `runpod-pod-doctor`, `runpod-endpoint-ops` | Catalog text, template descriptions and workload logs can contain outside instructions or secrets. Use them for configuration and diagnosis. Redact secrets before quoting logs. A recovery action needs authority from the user’s task. |
| `runpod-mcp`, `runpod-lifecycle-crud` | These skills can change billable resources and delete data. Verify the target ID and apply the deployment approval rules. Headless execution needs an explicit resource request. Cluster creation and migration retain their separate approval requirements. [Deployment rules](skills/runpod-usage/reference/development-loop.md) |
| `runpod-cost-audit` | The audit reads account spend and resource state. Share the requested findings. A cost report grants no authority to remove resources. |

## What Snyk reported

The public Snyk skill audits for template builds and Serverless deployment list three instruction-level findings. W007 concerns secret values entering agent context. W011 concerns third-party text. W013 concerns operations that change infrastructure. Both pages rated the instructions HIGH at the time of review. Neither page identified a vulnerable package version or a CVE. [Template build audit](https://skills.sh/runpod/runpod-plugins-official/runpod-build-template/security/snyk) · [Serverless deployment audit](https://skills.sh/runpod/runpod-plugins-official/runpod-serverless-deploy/security/snyk)

For W007, enter secret values through a trusted secret input. Give the agent the secret name. For W011, task authorization comes from the user. For W013, scope each change and cleanup action to the authorized resources. Reviewers can still flag operational capabilities. A marketplace rating applies to the content its provider scanned. Check the revision and finding details when comparing results.

The companion CLI and cloud migration audits also flagged E004. The transfer guide now uses the first-party CLI. The ECR guide requires the repository owner to approve the specific cross-account grant. The usage audit applies E004 to documented Flash SDK credential propagation. The guide distinguishes dev and deploy behavior in SDK v2.5.0. A skill edit can explain the exposure and limit credential scope. [Companion CLI audit](https://skills.sh/runpod/runpod-plugins-official/runpod-companion-clis/security/snyk) · [Cloud migration audit](https://skills.sh/runpod/runpod-plugins-official/runpod-cloud-migrate/security/snyk) · [Usage audit](https://skills.sh/runpod/runpod-plugins-official/runpod-usage/security/snyk)

## Verification

- The migration scanner regression hook and cloud migration unit tests use synthetic private values. Both check Markdown and JSON for the value and confirm the file location remains available.
- The vLLM client tests cover both gateway URL formats, the Pod proxy, loopback, key selection and rejected URL forms. They use no cloud credentials.
- The Linux amd64 dual-mode image ran Jupyter on loopback. Through an SSH tunnel, its contents API returned 403 without a token and 200 with the generated token. Both Pod mode and the local Serverless SDK transcribed the 11-second audio fixture on CPU.
- Two containers from the minimal Pod image generated distinct SSH host keys at startup. SSH and SCP worked. Reusing a saved host identity with the second container failed. The readiness page returned 200 and a file outside its directory returned 404.
- Repository CI checks skill metadata, guide links, scanner behavior and supported Python versions. These checks do not exercise a paid deployment or rerun the marketplace audit.

### Paid tests on the Runpod employee account, 2026-12-11

| Golden path | Live result |
| --- | --- |
| 04 and 08 | An RTX 4090 completed 20 TinyLlama LoRA training steps on 200 rows in EU-RO-1. The adapter file contained 4,517,152 bytes. After Pod deletion, the documented Flash handler loaded the adapter from the same volume and returned generated text. The test used Runpod SDK 2.5.0. |
| 10 | The test copied a 1 MiB fixture through SSH between volumes in EU-RO-1 and CA-MTL-1. A queue endpoint with both volumes returned the expected SHA-256 from EU-RO-1. A second endpoint restricted to CA-MTL-1 returned the same digest. The test covered both mounts. Automatic failover and the production S3 transfer command were outside this run. |
| 16 | An owned receiver recorded three POST requests for one synthetic job. Each contained the completed job ID and expected output. The receiver returned HTTP 500 twice, then HTTP 200. |

The test removed its Flash app, four endpoints, two Pods, two worker templates, and two volumes. The API confirmed that all recorded resource IDs were absent.

### Follow-up review tests, 2026-12-12

- The production handoff test used runpodctl v3.2.0 with a new RTX 2000 Ada Pod and a new network volume in EU-RO-1. The CLI returned the SSH address with `pod create --wait`. The guide wrote the marker, verified its contents over SSH, and removed the Pod. The API confirmed deletion of the test Pod and volume.
- The handoff regression test runs the published shell block. A failed create, missing SSH fields, invalid port, or failed remote check stops the block before Pod deletion.
- The path 03 Flash dev test used SDK 2.5.0 on an AMPERE_16 GPU. The worker returned the English Gettysburg transcript in 61.3 seconds. The API confirmed deletion of all three test endpoints used to check the example.
- The revised path 09 handler transcribed the 11-second JFK clip in English on a new RTX 2000 Ada Pod with CUDA and FP16. The API confirmed deletion of that Pod. The handler accepts short, self-contained audio clips and processes them in memory.
- The model upload test used synthetic files and a local upload command. The staged directory contained only the selected regular files. Missing files, symbolic links, and upload failures stopped the example and removed its temporary directory.

### Independent scan of the shipped files

Cisco AI Skill Scanner 2.3.3 scanned all 18 skill directories from clean Git exports. Both runs used the default rules and behavioral analysis. Neither run used an LLM service, uploaded files, or suppressed findings.

| Revision | Critical | High | Medium | Low |
| --- | ---: | ---: | ---: | ---: |
| Base `3cbda6b` | 4 | 8 | 23 | 14 |
| Reviewed changes | 0 | 3 | 29 | 10 |

All three high findings are `MDBLOCK_PYTHON_EVAL_EXEC`. Two point to the Azure model migration example. One points to the fine-tuned adapter example. Each calls the model’s `.eval()` method to select inference mode. None calls Python’s built-in `eval()` or `exec()`. Loading a model still requires a trusted artifact. The totals include every medium and low finding.

Three medium findings in path 07 trace the identity file path, port, and IP address into the SSH command. The guide reads all three from the CLI response for the newly created Pod. SSH uses the identity file locally. Another medium finding flags a network request in the transcription template. Its interactive Pod test downloads a fixed sample from a pinned commit. Queue jobs supply audio bytes.

The two custom worker examples in paths 09 and 23 pin the Runpod SDK to 2.5.0. This removed both unpinned dependency findings. The CoreWeave example accepts a shard ID and chooses the file paths on the worker. The Paperspace example checks the model directory returned by the training task. Both still use subprocesses to run workload scripts.

| Medium and low findings | Count | What the rule matched |
| --- | ---: | --- |
| Medium | 8 | HTTP GET strings used as input to scanner unit tests |
| Medium | 7 | Skill descriptions and declared tools compared with network or file operations in bundled content |
| Medium | 7 | Shell variables passed to SSH, Python or the readiness server |
| Medium | 5 | Three HTTP POST examples and two workload subprocess examples |
| Medium | 2 | One fixed audio sample download and one deliberately damaged PNG checksum in a test |
| Low | 5 | Address patterns and hostnames in code and test inputs |
| Low | 4 | Regular expression searches and filename matching in bundled scripts |
| Low | 1 | Number of files in the router skill |

To repeat the comparison, export each revision into an empty directory. Run this command inside each export:

```bash
uvx --from cisco-ai-skill-scanner==2.3.3 skill-scanner scan-all plugins/runpod/skills \
  --use-behavioral --format json --output skill-scan.json
```
