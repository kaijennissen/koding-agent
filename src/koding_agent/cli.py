"""Command line entry point: picks a mode and wires the core to a front end.

    koding-agent [PROMPT]       TUI; PROMPT, if given, is sent first
    koding-agent -p PROMPT      headless one-shot, pipe-clean output
    koding-agent --plain        line-based REPL

This is the only module that imports both the core and the front ends.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from koding_agent import __version__
from koding_agent.banner import (
    DEFAULT_LOGO_COLOURS,
    LOGO_COLOURS,
    RESET,
    LogoColours,
    print_banner,
    prompt_text,
)
from koding_agent.commands import canonical, parse_slash
from koding_agent.console import RED, print_event
from koding_agent.core import (
    DEFAULT_COMMAND_TIMEOUT,
    DEFAULT_MAX_TURNS,
    Context,
    LlmError,
    Message,
    OutOfTurns,
    ProviderConfig,
    SkillLibrary,
    initial_messages,
    load_context,
    load_skills,
    open_provider,
    provider_names,
    run_agent,
)
from koding_agent.tui import DEFAULT_THEME, THEME_NAMES

type Mode = Literal["headless", "plain", "tui"]


def positive_int(value: str) -> int:
    """argparse type: an int greater than zero."""
    n = int(value)
    if n <= 0:
        raise argparse.ArgumentTypeError(f"must be > 0, got {n}")
    return n


def positive_float(value: str) -> float:
    """argparse type: a float greater than zero."""
    x = float(value)
    if x <= 0:
        raise argparse.ArgumentTypeError(f"must be > 0, got {x}")
    return x


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        "koding-agent",
        epilog="environment: OLLAMA_HOST  Ollama base URL, e.g. http://localhost:11434 "
        "(default); OPENROUTER_API_KEY / OPENAI_API_KEY  key for --provider openrouter / openai",
    )
    parser.add_argument(
        "prompt", nargs="?", help="first message; opens the TUI with it already sent"
    )
    parser.add_argument(
        "-p",
        "--prompt",
        dest="headless_prompt",
        metavar="PROMPT",
        help="run PROMPT once without a UI and print the answer",
    )
    parser.add_argument(
        "--plain",
        action="store_true",
        help="use the line-based REPL instead of the TUI",
    )
    parser.add_argument(
        "--theme",
        default=DEFAULT_THEME,
        choices=THEME_NAMES,
        help="colour theme of the TUI (default: %(default)s)",
    )
    parser.add_argument(
        "--logo",
        dest="logo_colours",
        default=DEFAULT_LOGO_COLOURS,
        choices=LOGO_COLOURS,
        help="colours of the banner logo: one gradient, or one colour per letter "
        "(default: %(default)s)",
    )
    parser.add_argument(
        "-m",
        "--model",
        help="model to use (default: the provider's own; required for openrouter and openai)",
    )
    parser.add_argument(
        "-t",
        "--max-turns",
        default=DEFAULT_MAX_TURNS,
        type=positive_int,
        help="max turns",
    )
    parser.add_argument(
        "--command-timeout",
        default=DEFAULT_COMMAND_TIMEOUT,
        type=positive_float,
        help="seconds a bash command may run before it is killed (default: %(default)s)",
    )
    parser.add_argument(
        "-nc",
        "--no-context",
        action="store_true",
        help="do not load AGENTS.md from the current directory",
    )
    parser.add_argument(
        "--skills-dir",
        type=Path,
        metavar="DIR",
        default=Path(".agents/skills"),
        help="load skills from DIR/*/SKILL.md (default: %(default)s)",
    )
    parser.add_argument(
        "--no-skills", action="store_true", help="do not load any skills"
    )
    parser.add_argument(
        "--provider",
        default="ollama",
        choices=provider_names(),
        help="model provider (default: %(default)s)",
    )
    parser.add_argument(
        "--base-url",
        metavar="URL",
        help="provider endpoint: the bare host for ollama, the API root including /v1 "
        "for openai and openrouter (default: the provider's own; ollama: $OLLAMA_HOST)",
    )
    parser.add_argument(
        "--think",
        metavar="LEVEL",
        help="thinking level for the model, passed on as written; which levels exist is "
        "the model's choice (e.g. low, high, xhigh for the default ollama model)",
    )
    parser.add_argument(
        "--api-key-env",
        metavar="NAME",
        help="name of the environment variable holding the API key "
        "(default: the provider's own, e.g. OPENROUTER_API_KEY)",
    )
    parser.add_argument(
        "--timeout",
        type=positive_int,
        metavar="SECONDS",
        help="seconds per model request (default: the provider's own, 120)",
    )
    parser.add_argument(
        "-v", "--version", action="version", version=f"%(prog)s {__version__}"
    )
    args = parser.parse_args(argv)
    if args.headless_prompt and args.plain:
        parser.error("-p and --plain cannot be combined")
    if args.prompt and (args.headless_prompt or args.plain):
        parser.error("a positional PROMPT is only for the TUI; use -p PROMPT instead")
    return args


def select_mode(args: argparse.Namespace) -> Mode:
    if args.headless_prompt:
        return "headless"
    return "plain" if args.plain else "tui"


async def run_headless(
    prompt: str,
    cfg: ProviderConfig,
    max_turns: int,
    command_timeout: float,
    skills: SkillLibrary,
    cwd: Path,
    context: Context | None = None,
) -> None:
    async with open_provider(cfg) as provider:
        messages = initial_messages(
            context, skills.catalog(), command_timeout=command_timeout, cwd=cwd
        )
        messages.append({"role": "user", "content": prompt})
        try:
            answer, _ = await run_agent(
                messages,
                max_turns=max_turns,
                call=provider.complete,
                skills=skills,
                on_event=print_event,
                command_timeout=command_timeout,
                cwd=cwd,
            )
        except (LlmError, OutOfTurns) as e:
            sys.exit(f"{RED}{e}{RESET}")  # one-shot: report and fail
        print("\n" + answer + "\n")


async def run_plain(
    cfg: ProviderConfig,
    max_turns: int,
    command_timeout: float,
    skills: SkillLibrary,
    cwd: Path,
    context: Context | None = None,
    logo_colours: LogoColours = DEFAULT_LOGO_COLOURS,
) -> None:
    async with open_provider(cfg) as provider:

        def start_session() -> list[Message]:
            """A new history (system prompt only), announced with the banner."""
            print_banner(
                provider.model,
                context.path.name if context else None,
                skills.skills,
                logo_colours,
            )
            return initial_messages(
                context, skills.catalog(), command_timeout=command_timeout, cwd=cwd
            )

        messages = start_session()
        while True:
            try:
                prompt = input(prompt_text())
            except EOFError:
                return
            if prompt == "exit":
                return
            match parse_slash(prompt.strip()):
                case None:
                    pass
                case (name, _):
                    if canonical(name) == "new":
                        messages = start_session()
                    else:
                        print(f"{RED}Unknown command: /{name}{RESET}")
                    continue
            messages.append({"role": "user", "content": prompt})
            try:
                answer, messages = await run_agent(
                    messages,
                    max_turns=max_turns,
                    call=provider.complete,
                    skills=skills,
                    on_event=print_event,
                    command_timeout=command_timeout,
                    cwd=cwd,
                )
            except (LlmError, OutOfTurns) as e:
                # Keep the session: history is still valid, so the user can retry
                # (or, after OutOfTurns, ask the agent to continue).
                print(f"{RED}{e}{RESET}")
                continue
            print("\n" + answer + "\n")


async def run_tui(
    cfg: ProviderConfig,
    max_turns: int,
    first_prompt: str | None,
    command_timeout: float,
    skills: SkillLibrary,
    cwd: Path,
    theme: str,
    context: Context | None = None,
    logo_colours: LogoColours = DEFAULT_LOGO_COLOURS,
) -> None:
    from koding_agent.tui.app import AgentApp  # keeps Textual off the -p path

    async with open_provider(cfg) as provider:
        app = AgentApp(
            provider.complete,
            model=provider.model,
            think=cfg.think,
            max_turns=max_turns,
            first_prompt=first_prompt,
            command_timeout=command_timeout,
            skills=skills,
            context=context,
            cwd=cwd,
            theme=theme,
            logo_colours=logo_colours,
        )
        await app.run_async()


def cli(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    cwd = Path.cwd()
    context = None if args.no_context else load_context()
    skills = load_skills(None if args.no_skills else args.skills_dir)
    cfg = ProviderConfig(
        provider=args.provider,
        model=args.model,
        base_url=args.base_url,
        timeout=args.timeout,
        api_key_env_var=args.api_key_env,
        think=args.think,
    )
    try:  # provider setup errors (bad model, missing key) end the run cleanly
        match select_mode(args):
            case "headless":
                asyncio.run(
                    run_headless(
                        prompt=args.headless_prompt,
                        cfg=cfg,
                        max_turns=args.max_turns,
                        command_timeout=args.command_timeout,
                        skills=skills,
                        cwd=cwd,
                        context=context,
                    )
                )
            case "plain":
                asyncio.run(
                    run_plain(
                        cfg=cfg,
                        max_turns=args.max_turns,
                        command_timeout=args.command_timeout,
                        skills=skills,
                        cwd=cwd,
                        context=context,
                        logo_colours=args.logo_colours,
                    )
                )
            case "tui":
                if not (sys.stdin.isatty() and sys.stdout.isatty()):
                    sys.exit(
                        "The TUI needs an interactive terminal. "
                        "Use -p PROMPT for a one-shot run, or --plain for the REPL."
                    )
                asyncio.run(
                    run_tui(
                        cfg,
                        max_turns=args.max_turns,
                        first_prompt=args.prompt,
                        command_timeout=args.command_timeout,
                        skills=skills,
                        cwd=cwd,
                        context=context,
                        theme=args.theme,
                        logo_colours=args.logo_colours,
                    )
                )
    except LlmError as e:
        sys.exit(f"{RED}{e}{RESET}")


if __name__ == "__main__":
    cli()
