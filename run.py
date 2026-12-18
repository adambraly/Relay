import os
import sys
import traceback

if __name__ == "__main__":
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    if sys.argv[1:] == ["--self-test"]:
        try:
            from relay.check import check

            check()
        except Exception:
            with open("relay-check.log", "w", encoding="utf-8") as log:
                traceback.print_exc(file=log)
            raise SystemExit(1)
        raise SystemExit(0)
    from relay.window import Window, application

    app = application()
    window = Window()
    window.show()
    raise SystemExit(app.exec())
