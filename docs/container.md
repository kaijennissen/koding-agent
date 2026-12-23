# Running koding-agent in a Docker container

The strongest isolation that still runs **your checkout** and **every backend**, so it
is what you use to develop this agent and for Ollama. It is hardened — non-root
user, read-only root filesystem, all capabilities dropped, resource limits — but it
shares the host kernel and keeps open network, so it is not a perfect sandbox. The
agent works on an independent clone mounted at `/workspace`; the harness is a read-only
copy in the image. Your working tree is never touched.

For the strongest boundary, see [docs/sbx-kit.md](sbx-kit.md): a microVM with an
egress allowlist, a released build, OpenRouter only.

## Build

```sh
docker build --tag agent_sandbox --file Dockerfile .
```

The image has Python, `uv`, Node.js (for pyright), `git`, `curl`, `jq` and `vim`.
Other toolchains need to be added to the `Dockerfile`; the agent cannot install system
packages.

## Run

```sh
# 1. Create a fresh clone of the target repository (URL or local path).
WORKSPACE=/tmp/agent-workspace
rm -rf "$WORKSPACE"
git clone --no-hardlinks "$REPO" "$WORKSPACE"   # REPO=. to work on this repository

# 2. Run one agent invocation against the clone.
docker run --rm -it \
    --read-only --tmpfs /tmp:size=64m \
    --cap-drop ALL --security-opt no-new-privileges \
    --pids-limit 100 --memory 4g --cpus 2 \
    --add-host=host.docker.internal:host-gateway \
    --volume "$WORKSPACE":/workspace \
    agent_sandbox \
    /opt/app/bin/koding-agent --max-turns 25 --prompt "..."

# 3. Review the changes on the host before you push anything.
git -C "$WORKSPACE" status
git -C "$WORKSPACE" diff
```

Omit `--prompt` for the TUI (keep `-it`), add `--plain` for the REPL, or omit the
trailing command for a shell inside the same container.

## Notes

- Inside the container, `uv run pytest`, `uv run ruff check`, `uv run pyright` and
  `uv run pre-commit run` work in `/workspace`. uv creates `/workspace/.venv` on first
  use, which needs network access to PyPI. Caches live under `/workspace` because
  `/tmp` is small and `noexec`.
- Environment variables are not forwarded, so pass the ones you use explicitly:
  `-e KODING_AGENT_CO_AUTHOR` for commit attribution (see
  [../README.md#commit-attribution](../README.md#commit-attribution)), and
  `-e GIT_AUTHOR_NAME -e GIT_AUTHOR_EMAIL` plus `-e GIT_COMMITTER_NAME
  -e GIT_COMMITTER_EMAIL`, because the image runs as an unprivileged user with no home
  directory and therefore no `~/.gitconfig` — `git commit` fails without an identity.
- The container still has network access, so it can reach Ollama on the host.
- Only clone repositories you are willing to let the agent modify. Don't put
  credentials (SSH keys, tokens, `.env` files) into the clone.
- On a Linux host the clone must be writable by UID 1000 (the container's `agent` user).
