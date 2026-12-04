import sys


def main(argv: list[str] | None = None) -> None:
    """Start the Tk interface by default, or the pywebview interface with --web."""
    args = sys.argv[1:] if argv is None else argv
    if "--web" in args:
        from cocmacro.webapp import main as web_main

        web_main()
    else:
        from cocmacro.gui import main as gui_main

        gui_main()


if __name__ == "__main__":
    main()
