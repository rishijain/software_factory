"""The factory orchestrator.

usage: python3.12 factory/orchestrator start [--fake] | stop | status | build <project> | init <project> [path]

This file must stay readable by old Pythons, so that it can say what is wrong.
"""
import sys

MINIMUM = (3, 11)


def main():
    if sys.version_info < MINIMUM:
        sys.exit("The orchestrator needs Python %d.%d or later; this is %s.\n"
                 "Install one with `brew install python@3.12`, then run: python3.12 factory/orchestrator <command>"
                 % (MINIMUM + (sys.version.split()[0],)))
    import cli
    sys.exit(cli.main(sys.argv[1:]))


if __name__ == "__main__":
    main()
