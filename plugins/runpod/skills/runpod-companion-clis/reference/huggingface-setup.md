---
concepts: [container-image]
---

# HuggingFace CLI — one-time setup

Install the `hf` CLI (only needed once, if `hf version` fails). Auth and `hf download`
recipes are in [`huggingface.md`](huggingface.md).

Choose a reviewed version of `huggingface_hub` at or above 0.34.0, the first release with the `hf` entry point. Install it in an isolated tool environment before authentication. For Linux or WSL with `uv` installed:

```bash
uv tool install "huggingface_hub==${HF_CLI_VERSION:?Set the reviewed CLI package version}"
hf version
```

On macOS, the Homebrew alternative is `brew install hf`. Verify the installed version before use. [Hugging Face CLI guide](https://huggingface.co/docs/huggingface_hub/guides/cli)
