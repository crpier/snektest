"""Run one trusted behavioral witness outside scorer classification."""

lazy import asyncio
lazy import inspect
lazy import runpy
lazy import sys


def main() -> int:
    try:
        namespace = runpy.run_path("witness.py", run_name="__main__")
        if sys.argv[1:]:
            value = namespace[sys.argv[1]]()
            if inspect.iscoroutine(value):
                asyncio.run(value)
    except BaseExceptionGroup as group:
        if group.split(AssertionError)[1] is not None:
            raise
        print("assertion")
        return 1
    except AssertionError:
        print("assertion")
        return 1
    print("pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
