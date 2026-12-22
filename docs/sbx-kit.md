# Running koding-agent in a Docker sandbox (sbx kit)

A [v3 sandbox kit](https://github.com/docker/sandbox-kit-spec) that runs
koding-agent in an `sbx` microVM, on OpenRouter's EU endpoint through the host
proxy. The container setup in the README is the alternative for plain Docker.
The kit is for `sbx`: the API key never enters the VM, and egress is limited to
an allowlist.

The kit is built from this checkout, so it always ships the code next to it.
Ollama and the `openai` provider are not supported by the kit; nothing in the
sandbox can reach them.

## What ships

| File | Role |
|---|---|
| [`koding-agent.yaml`](../koding-agent.yaml) | the descriptor: version claim, network policy, credentials, git identity |
| [`koding-agent.dockerfile`](../koding-agent.dockerfile) | the image: base, the agent built from this checkout into a root-owned venv and gated against the declared version, launcher, briefing skill, git wiring |
| [`kit/koding-agent-wrapper`](../kit/koding-agent-wrapper) | the launcher: provider and model defaults, and the union `--skills-dir` that exposes the briefing next to the repo's skills |
| [`kit/skills/sandbox-notes/SKILL.md`](../kit/skills/sandbox-notes/SKILL.md) | the kit briefing, as a skill (see "What it cannot do") |

The descriptor sits at the repository root on purpose. `sbx` builds a local kit
with the descriptor's own directory as the build context, and a descriptor
anywhere else could not `COPY src/`. `koding-agent.dockerfile` is separate from
the development `Dockerfile`; they share nothing at build time.

## Setup

```bash
sbx secret set openrouter --sandbox koding-agent   # or drop --sandbox for global
sbx secret set github --sandbox koding-agent       # optional: a fine-grained PAT

sbx run /path/to/koding-agent --name koding-agent /path/to/target-repo
```

- **`sbx` names the agent after the kit directory.** The name has to be a valid
  agent name: a directory called `sbx_kit_33f` fails with `unknown agent`, and
  so does `./`, whose name is `.`. Use an absolute path to a directory named
  `koding-agent`, or a symlink with that name.
- A secret must exist **before** the sandbox is created, and `sbx rm` deletes
  sandbox-scoped secrets.
- The `github` credential needs a binding in `~/.config/sbx/credentials.yaml`.
  Because the credential is optional, a missing binding fails silently at the
  first push:

  ```yaml
  bindings:
    github:
      apiKey:
        domains: [api.github.com, github.com]
  ```

- An edited kit needs a new sandbox.

No arguments opens the TUI, `-p "…"` runs once headless, `--plain` is the REPL.
The TUI needs a terminal.

## Port checklist

| Question | Answer |
|---|---|
| Config file | None. Everything is a flag or an environment variable. |
| Provider and endpoint | `--provider openrouter`, whose built-in base URL is `https://eu.openrouter.ai/api/v1`. The kit does not pass `--base-url`. |
| Key variable | `OPENROUTER_API_KEY`, read from the environment. Inside the VM it holds the placeholder `proxy-managed`; the host proxy swaps in the real key. |
| Default model | `anthropic/claude-opus-5.5`, set by the launcher. The agent has no default model for OpenRouter. |
| Residency | The kit pins the host, not the provider. `eu.openrouter.ai` is allowed; `openrouter.ai` has a hard `deny`. |
| Routing, `data_collection` | Not expressible. The request body is `{model, stream, messages}`, so the kit cannot ask OpenRouter to skip providers that retain prompts. Set that on the OpenRouter side (account privacy settings or an API-key guardrail). |
| Prompt caching | None. Every turn re-sends the history at full price. |
| Credential store that shadows the proxy | None. No login flow, no `auth.json`. |
| Phone-home | None. No update check, catalog fetch or telemetry. |
| Instructions | The repo's `AGENTS.md` in the working directory loads as project context. The kit briefing ships as a skill. Nothing is read from `$HOME`. |

## Decisions that are not obvious

- **Built from the checkout, not a pinned commit.** The image installs this
  repository into `/opt/koding-agent`, root-owned, using `uv.lock`. The agent
  cannot edit its own harness, and its dependencies are as pinned as the code.
- **`args.version` is a claim, not a pin.** The published version and tag come
  from it, so it is set by hand and must equal `version` in `pyproject.toml`.
  The image build re-reads `pyproject.toml` and fails with
  `version mismatch: descriptor says X, pyproject.toml says Y`;
  `tests/koding_agent/test_kit.py` catches it earlier.
- **Python is tight.** The project needs `>=3.14.4`. `UV_PYTHON_DOWNLOADS=never`
  makes a bump of that floor a build error instead of a silent download. When
  it fails, the base image needs a newer digest first.
- **Defaults live in a launcher script, not the entrypoint.**
  `/usr/local/bin/koding-agent` is a small `sh` wrapper that adds
  `--provider openrouter --model …` ahead of the user's arguments. argparse
  takes the last occurrence, so `-m`, `--provider` and the rest still override.
  It is a wrapper so the defaults also hold for `sbx exec … koding-agent` and a
  shell.
- **No trust hook.** The agent loads the working directory's `AGENTS.md` and
  skills unconditionally, so there is nothing to approve and the descriptor has
  no `lifecycle@1` capability.

## What it cannot do

- **The briefing is a skill, not context.** The agent reads `AGENTS.md` from
  the working directory only, which is the mounted repo and must stay
  untouched. The wrapper points `--skills-dir` at a union directory (the repo's
  skills symlinked in, plus the kit's). Consequences: the skill's description is
  always in the system prompt but its body loads only if the model asks for it,
  and `--no-skills` also drops the briefing. A repo skill directory named
  `sandbox-notes` is skipped in favour of the kit's; a repo skill whose
  frontmatter *name* collides still makes `load_skills` raise, which the agent
  treats as fatal.
- **The model id is checked by OpenRouter only.** An id the EU endpoint does
  not serve comes back as an HTTP error.

## Network

The policy uses the `runtime` phase only. An absent phase grants nothing, so
creation requests no egress.

| Allowed | Methods | Why |
|---|---|---|
| `eu.openrouter.ai:443` | any | the model endpoint |
| `github.com`, `codeload.github.com` | any | git clone, fetch, push; archive downloads |
| `api.github.com` | GET, HEAD, POST, PATCH, PUT | `gh` and the API |
| `pypi.org`, `files.pythonhosted.org` | GET, HEAD | the mounted repo's Python dependencies |
| `registry.npmjs.org` | GET, HEAD | the mounted repo's Node dependencies |
| `release-assets.githubusercontent.com`, `objects.githubusercontent.com` | GET, HEAD | `uv`'s managed interpreters |

| Denied | Why |
|---|---|
| `openrouter.ai` | The global, non-EU endpoint. Without a deny it is only default-denied, and a user can lift that from an approval prompt. A deny cannot be lifted that way. |
| `api.github.com`, `DELETE` | Deny wins when policies compose, so a broader allow elsewhere cannot bring deletes back. |

**The open registries have a cost.** Their dependencies are unknown at build
time, so the agent can install arbitrary code, and each registry is a read
channel: anything the agent encodes in a request path leaves the sandbox.
Uploads are not allowed. The agent cannot use the registries to replace its own
harness (see "Image").

**A running sandbox can be narrowed.** The kit's `deny` entries cannot be
changed after create; its `allow` entries can be overridden per sandbox, and a
new kit needs a new sandbox:

```bash
sbx policy deny network --sandbox <name> registry.npmjs.org,pypi.org,files.pythonhosted.org
sbx policy rm network --sandbox <name> --resource registry.npmjs.org --force   # and back
```

Narrowing does not revoke the upstream token or take back a credential a
process in the VM has already read. A machine-wide policy only adds to the
kit's allows, so it can permit methods the kit leaves out. `sbx kit inspect`
and `sbx policy ls` hide entries bounded by method; `sbx policy check http
--sandbox <name> --method DELETE https://api.github.com/repos/o/r` answers for
them.

## GitHub

- **The token decides; the network policy only backstops it.** Use a
  fine-grained PAT limited to the repos in play, with Contents and Pull
  requests write, and without Workflows and Administration. A prompt-injected
  agent can use the token anywhere it is valid.
- **The credential is optional.** Without it, public repos still clone; pushes
  and `gh` fail. Git exits at once instead of prompting.
- **Git uses HTTPS only.** Port 22 is not reachable, so a system `insteadOf`
  rewrites SSH URLs to HTTPS, and `gh auth git-credential` supplies the
  placeholder the host proxy swaps for the real token.
- **Commit identity** comes from the host's git config through the optional
  `git-identity@1`.

## Image

- **Base:** `docker.io/sbx/shell-image`, pinned `<tag>@<digest>` so Dependabot
  can maintain it.
- **The agent cannot replace its own harness.** It is installed as root into
  `/opt/koding-agent`, with the launcher at `/usr/local/bin/koding-agent`. The
  registries are open, so an agent-owned install would make the pin advisory.
- **`ENTRYPOINT` is the absolute launcher path.** `~/.local/bin` and the npm
  global bin directory come before `/usr/local/bin` on `PATH`, so a same-named
  executable the agent installs shadows the pinned one for a bare name, and
  takes the launcher's defaults with it. The residual: `sbx exec <sandbox>
  koding-agent` still goes through `PATH`. Use the absolute path when the
  defaults matter.
- `USER agent`, `WORKDIR /home/agent/workspace`.

## Changing the kit

`sbx` builds a local kit itself, so nothing has to be published while you
iterate. Use a throwaway sandbox name.

```bash
sbx kit inspect /path/to/koding-agent            # builds it; shows policy and credentials
sbx create /path/to/koding-agent --name ka-test /path/to/repo
sbx exec -w /path/to/repo ka-test -- koding-agent -t 3 -p "say hi via exit"
sbx policy ls ka-test
sbx rm --force ka-test
sbx kit builder rm --force                       # drops the build cache
```

`docker buildx build . -f koding-agent.yaml --load -t koding-agent-kit:dev` runs
the kit frontend and the image's build gates without `sbx`. CI does the same
(`.github/workflows/kit.yml`) and does not publish.

## Bumping the version

Set `args.version.default` in `koding-agent.yaml` to `version` in
`pyproject.toml` in the same commit. Also re-check after upstream changes:

- `requires-python` still fits the base image's Python
- `OPENROUTER_API_KEY` is still the only credential the agent reads, and the
  built-in OpenRouter base URL still points at `eu.openrouter.ai`
  (`core/providers.py`, `OPENAI_PRESETS`)
- the request body still cannot carry a `provider` block; if it can, set
  `data_collection: "deny"` and update the checklist
- the agent still has no config file or home-directory instruction file, and
  `load_skills` and `load_context` still read one skills directory and the
  working directory's `AGENTS.md`; otherwise re-check the wrapper

## Verification status

Checked with `sbx` 0.57.0 on an arm64 host, against the repo-root layout.

| Check | Status |
|---|---|
| `sbx kit inspect` builds the kit from the repo root with the repo's `.dockerignore` | verified |
| The build fails when the declared version differs from `pyproject.toml` | verified |
| Sandbox from the local kit: `koding-agent --version`, launcher present, briefing skill present | verified |
| Harness directory is not writable by `agent` | verified |
| A headless `-p` turn completes against OpenRouter through the proxy | verified |
| `sbx create` from a directory named with underscores, or `./` | fails (`unknown agent`); see "Setup" |
| amd64 build, network allow and deny behaviour, `GH_TOKEN` swap, `git push`, TUI under `sbx run` | not re-checked after the port |
