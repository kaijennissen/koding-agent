import subprocess
from pathlib import Path


def read_git_branch(cwd: Path) -> str | None:
    """Return the current branch, or None when Git or a repository is unavailable."""
    try:
        result = subprocess.run(
            ["git", "-C", str(cwd), "branch", "--show-current"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except OSError, subprocess.TimeoutExpired:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None
