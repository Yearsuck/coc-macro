import sys
import traceback

from cocmacro import paths, runlog


def main(argv: list[str] | None = None) -> None:
    """Start the web interface; the old Tk window with --tk, or when the web one cannot open."""
    args = sys.argv[1:] if argv is None else argv
    if "--tk" not in args:
        try:
            from cocmacro.webapp import main as web_main

            web_main()
            return
        except Exception:                 # no WebView2 on this PC, or pywebview missing: never leave it windowless
            # the packaged exe has no console: keep the reason in data/logs/account_0.log
            runlog.write_log(paths.data_dir(), 0, "No se pudo abrir la interfaz web:" + chr(10) + traceback.format_exc())
    from cocmacro.gui import main as gui_main

    gui_main()


if __name__ == "__main__":
    main()
