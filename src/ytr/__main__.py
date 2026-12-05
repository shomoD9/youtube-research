"""Send Python's `-m ytr` invocation to the console entry point in cli.py."""

from .cli import main


if __name__ == "__main__":
    # Return the same exit status as the installed ytr command.
    raise SystemExit(main())
