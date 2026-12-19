import sys

if sys.version_info < (3, 11):
    raise SystemExit("Требуется Python 3.11 или новее.")
try:
    from .ui import main
except ImportError as error:
    raise SystemExit(f"Проверьте наличие Python и Tkinter: {error}") from error

main()
