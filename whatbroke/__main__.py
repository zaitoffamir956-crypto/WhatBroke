import sys

if sys.version_info < (3, 11):
    raise SystemExit("Требуется Python 3.11 или новее.")
try:
    from .ui import App, main, tk
except ImportError as error:
    raise SystemExit(f"Проверьте наличие Python и Tkinter: {error}") from error


def check_window():
    """Exercise the normal widgets without loading or writing user history."""
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        root = tk.Tk()
        try:
            app = App(root, Path(tmp))
            root.update()
            if not (root.winfo_viewable() and app.tree.winfo_ismapped() and app.new.winfo_ismapped()):
                raise SystemExit("Window did not open")
            print(f"OK: WhatBroke GUI, Python {sys.version.split()[0]}, Tk {root.tk.call('info', 'patchlevel')}")
        finally:
            root.destroy()


if sys.argv[1:] == ["--check"]:
    check_window()
else:
    main()
