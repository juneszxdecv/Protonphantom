from __future__ import annotations


def main() -> int:
    from .ui import PhantomApplication

    return PhantomApplication().run(None)


if __name__ == "__main__":
    raise SystemExit(main())
