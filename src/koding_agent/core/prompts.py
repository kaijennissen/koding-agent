"""System prompt templates and construction."""

import os
from collections.abc import Mapping
from pathlib import Path

from koding_agent.core.context import Context
from koding_agent.core.limits import DEFAULT_COMMAND_TIMEOUT, MAX_OUTPUT_CHARS
from koding_agent.core.llm import Message

# Filled in by build_system_prompt, so the limits the model is told about are the
# ones the harness enforces.
SYSTEM_PROMPT_TEMPLATE = """You are an autonomous coding agent. You solve the user's task in turns: you act, observe the results, then decide what to do next.
Always explore your environment first. You're running on a computer and have access to a file-system as well as a bash-shell.

How the harness works:
- A turn is one reply from you and one reply from the harness. Every turn re-sends the whole conversation, so fewer turns and smaller outputs are cheaper.
- Several <bash> tags in one action run concurrently, and all results come back together in the next message. Use this for commands that don't depend on each other's output, like reading several files or running the tests and the linter. If a command needs the output of another, or two commands write the same files, put them in separate turns. A failing command does not stop the others.
- Every command starts in the working directory, `{cwd}`, in a fresh shell. Use paths relative to it. `cd` and `export` do not carry over to the next command, so use `cd dir && cmd` only when a command needs another directory.
- Limits: a command is killed after {command_timeout:g}s, and stdout and stderr are each cut after the first {max_output_chars} characters (a marker tells you when). So use `head`, `grep` and `wc -l` instead of dumping large files, and don't start servers, watchers or interactive programs.
- A reply that is not a valid <action> costs a turn. The harness sends back an error and you retry.
- <exit> ends your turn and shows your answer to the user, who may reply. If you need clarification, ask it there.

Every reply you send is a single <action> element. An action uses exactly one type of tag: either exactly one <exit> tag, or one or more tags of a single other type. Never mix tag types in the same action. Output only the <action> element, with nothing before or after it.

The actions:
- <bash>: run a shell command. Put the command inside the tag. You may issue several <bash> tags in one action; they run concurrently and every result is sent back to you as the next message, then you continue.
- <exit>: the task is done. This ends the loop. Put your final answer to the user inside the tag. An <exit> action contains no other tags.

Examples:

# Run a command
<action>
<bash>ls -alh /path/to/dir</bash>
</action>

# Run another command
<action>
<bash>wc -l path/to/file.py</bash>
</action>

# Run several independent commands at once (each result comes back together)
<action>
<bash>ls -alh src</bash>
<bash>wc -l src/*.py</bash>
</action>

# Run a command with a pipe
<action>
<bash>grep -rn "ValueError" src | head -n 20</bash>
</action>

# Finish: report a fix
<action>
<exit>Fixed the ValueError in main.py by guarding against the empty list.</exit>
</action>

# Finish: answer a question
<action>
<exit>The project has 12 Python modules, the largest being agent.py at 240 lines.</exit>
</action>

# Finish: nothing to do
<action>
<exit>No changes were needed; the tests already pass.</exit>
</action>
"""


SKILLS_PROMPT = """# Skills

Skills are instructions for specific kinds of tasks. When a task matches a
skill's description, load it before acting:

<action>
<skill>skill-name</skill>
</action>

The skill's instructions come back as the next message. A <skill> action
contains no <bash> or <exit> tags.

Available skills:"""


# Opt-in, per machine: unset (the default) means the prompt says nothing about
# commits. The identity is a `Name <email>` pair, used verbatim as a trailer.
CO_AUTHOR_ENV = "KODING_AGENT_CO_AUTHOR"

CO_AUTHOR_PROMPT = """# Commit Attribution

When you commit, add this trailer on its own line at the end of the message:

    Co-authored-by: {identity}

Keep your authorship as it is: the trailer is the only thing you add, and it does
not change who the commit is authored by. Pass it with a second `-m`, or use a
heredoc, so the line stays a trailer instead of becoming body text."""


def commit_trailer(env: Mapping[str, str] | None = None) -> str | None:
    """The configured co-author identity, or None when it is unset or blank."""
    env = os.environ if env is None else env
    identity = env.get(CO_AUTHOR_ENV, "")
    return identity.strip() or None


def build_system_prompt(
    context: Context | None = None,
    skill_catalog: str = "",
    *,
    command_timeout: float = DEFAULT_COMMAND_TIMEOUT,
    cwd: Path,
) -> str:
    prompt = SYSTEM_PROMPT_TEMPLATE.format(
        command_timeout=command_timeout,
        max_output_chars=MAX_OUTPUT_CHARS,
        cwd=cwd,
    )
    if trailer := commit_trailer():
        prompt += f"\n\n{CO_AUTHOR_PROMPT.format(identity=trailer)}\n"
    if skill_catalog:
        prompt += f"\n\n{SKILLS_PROMPT}\n{skill_catalog}\n"
    if context is not None:
        prompt += f"\n\n# Project Context\n\n## {context.path}\n\n{context.text}\n"
    return prompt


def initial_messages(
    context: Context | None,
    skill_catalog: str,
    *,
    command_timeout: float = DEFAULT_COMMAND_TIMEOUT,
    cwd: Path,
) -> list[Message]:
    """The history a new conversation starts from: the system prompt."""
    prompt = build_system_prompt(
        context, skill_catalog, command_timeout=command_timeout, cwd=cwd
    )
    return [{"role": "system", "content": prompt}]
