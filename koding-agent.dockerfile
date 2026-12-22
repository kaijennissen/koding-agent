# The sbx kit image. The build context is this repository's root (sbx uses the
# descriptor's directory, koding-agent.yaml sits next to src/), so the agent is
# built from the checkout rather than from a pinned commit. Everything else
# follows the shared v3 image shape in docs/sbx-kit.md, "Image".
#
# This is not the development image: that is ./Dockerfile.

# Pinned <tag>@<digest> so Dependabot can maintain it.
FROM docker.io/sbx/shell-image:latest@sha256:72d57437e857aab8e6ca867a2af36b2de03d3bfee28e5e582809d1c5a5e59c13

# Supplied by `args` in koding-agent.yaml: the version the descriptor claims
# this checkout contains, checked against pyproject.toml below.
ARG KODING_AGENT_VERSION

# Into a root-owned venv, honouring uv.lock, so the dependency set is as pinned
# as the agent. `--no-editable` copies the package into the venv, so the source
# copy can go.
USER root
COPY pyproject.toml uv.lock LICENSE /tmp/koding-agent-src/
COPY src/ /tmp/koding-agent-src/src/
RUN set -eu; \
    cd /tmp/koding-agent-src; \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/koding-agent \
      uv sync --locked --no-dev --no-editable; \
    got=$(grep -m1 '^version' pyproject.toml | grep -oE '[0-9]+\.[0-9]+\.[0-9]+'); \
    [ "$got" = "$KODING_AGENT_VERSION" ] \
      || { echo "koding-agent version mismatch: descriptor says $KODING_AGENT_VERSION, pyproject.toml says $got" >&2; exit 1; }; \
    cd /; rm -rf /tmp/koding-agent-src /root/.cache/uv; \
    /opt/koding-agent/bin/koding-agent --version

# koding-agent has no config file and reads no instruction file from $HOME;
# its one briefing channel is a skill dir. The wrapper (see its header) sets
# the kit's defaults however the agent is started, and exposes the kit's
# briefing skill alongside the mounted repo's own skills via a union
# --skills-dir. The skill dir is root-owned: it is the kit's content, not the
# agent's.
COPY --chmod=0755 kit/koding-agent-wrapper /usr/local/bin/koding-agent
# --chmod so a restrictive checkout umask cannot leave the skill unreadable.
COPY --chmod=0755 kit/skills/ /opt/koding-agent/kit-skills/

RUN git config --system credential.https://github.com.helper '!gh auth git-credential' \
 && git config --system url."https://github.com/".insteadOf git@github.com: \
 && git config --system --add url."https://github.com/".insteadOf ssh://git@github.com/

ENV GIT_TERMINAL_PROMPT=0

USER agent
WORKDIR /home/agent/workspace

# Absolute, so a shadowing executable on PATH cannot take the defaults above
# with it (docs/sbx-kit.md, "Image").
ENTRYPOINT ["/usr/local/bin/koding-agent"]
CMD []
