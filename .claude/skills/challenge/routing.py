"""Resolve the reviewer choice without making a model call."""

import argparse
import shutil


def route(critic, stakes=None):
    if critic != "auto":
        return critic
    if stakes is None:
        raise ValueError("classify the stakes before using automatic routing")
    if stakes == "consequential":
        return "confirm"
    # Claude only when it is the only one installed. With neither, review.py reports the missing Codex.
    return "claude" if installed() == ["claude"] else "codex"


def installed():
    """Reviewer CLIs on PATH, found the way review.py finds them. Installed does not mean signed in."""
    return [name for name in ("codex", "claude") if shutil.which(name)]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("critic", choices=("auto", "codex", "claude", "both", "measure"))
    cli.add_argument("--stakes", choices=("routine", "consequential"))
    args = cli.parse_args()
    try:
        choice = route(args.critic, args.stakes)
        print(choice)
        if choice == "confirm":
            print("installed: " + (", ".join(installed()) or "none"))
    except ValueError as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
