"""Desktop comparison workspace. All system reads run outside Tk's event loop."""
import os
import platform
import queue
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import core

INK, MUTED, LINE = "#191c20", "#535e6b", "#d9dfe5"
PAPER, BAR, BLUE = "#ffffff", "#f5f7f9", "#095bb5"
FACE = {"Windows": "Segoe UI", "Darwin": "Helvetica Neue"}.get(platform.system(), "DejaVu Sans")


def font(size=10, bold=False):
    return (FACE, size, "bold" if bold else "normal")


def label(parent, text, size=10, bold=False, color=INK, **kwargs):
    return tk.Label(parent, text=text, fg=color, bg=parent["bg"], font=font(size, bold),
                    bd=0, padx=0, pady=0, anchor="w", **kwargs)


def button(parent, text, action, primary=False):
    if platform.system() == "Darwin":
        return ttk.Button(parent, text=text, command=action)
    bg, fg = (BLUE, PAPER) if primary else (parent["bg"], INK)
    control = tk.Button(parent, text=text, command=action, bg=bg, fg=fg, bd=0,
                        relief="flat", font=font(10, primary), padx=14, pady=7,
                        highlightthickness=1, highlightbackground=bg, highlightcolor=BLUE,
                        activebackground="#084988" if primary else "#dce6f1",
                        activeforeground=fg, cursor="hand2")
    control.bind("<Enter>", lambda e: control.configure(bg="#064a96" if primary else "#e6ebf0"))
    control.bind("<Leave>", lambda e: control.configure(bg=bg))
    return control


def auto_scroll(bar, target, start, end):
    bar.set(start, end)
    if float(start) <= 0 and float(end) >= 1:
        bar.pack_forget()
    elif not bar.winfo_manager():
        bar.pack(side="right", fill="y", before=target)


def rule(parent):
    tk.Frame(parent, height=1, bg=LINE).pack(fill="x")


def stamp(item):
    return datetime.fromisoformat(item["time"]).astimezone().strftime("%d.%m.%Y   %H:%M:%S")


def readonly(widget, text):
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("1.0", text)
    widget.configure(state="disabled")
    widget.yview_moveto(0)


class Capture(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root, bg=PAPER)
        self.app = app
        self.title("Новый снимок")
        self.transient(app.root)
        self.minsize(540, 430)
        self.geometry(f"600x455+{max(0,app.root.winfo_rootx()+90)}+{max(0,app.root.winfo_rooty()+40)}")
        self.grab_set()
        self.bind("<Escape>", lambda e: self.destroy())
        label(self, "Новый снимок", 16, True).pack(anchor="w", padx=24, pady=(18, 4))
        label(self, "Параметры системы и список обновлений включены автоматически.",
              color=MUTED).pack(anchor="w", padx=24)
        label(self, "Название (необязательно)", bold=True).pack(anchor="w", padx=24, pady=(20, 6))
        self.note = ttk.Entry(self, font=font(11))
        self.note.pack(fill="x", padx=24, ipady=4)
        self.note.focus_set()
        tools = tk.Frame(self, bg=PAPER)
        tools.pack(fill="x", padx=24, pady=(14, 3))
        label(tools, "Файлы", bold=True).pack(side="left")
        button(tools, "Убрать из списка", self.remove).pack(side="right")
        button(tools, "Добавить…", self.choose).pack(side="right")
        bottom = tk.Frame(self, bg=BAR, padx=20, pady=14)
        bottom.pack(side="bottom", fill="x")
        self.submit = button(bottom, "Сделать снимок", self.start, True)
        self.submit.pack(side="right")
        button(bottom, "Отмена", self.destroy).pack(side="right", padx=8)
        label(self, "Сохраняются пути и хеши. Содержимое файлов не копируется.", 9,
              color=MUTED).pack(side="bottom", anchor="w", padx=24, pady=(6, 15))
        frame = tk.Frame(self, bg=PAPER)
        frame.pack(fill="both", expand=True, padx=24)
        self.files = tk.Listbox(frame, font=font(), selectmode="extended", bd=0,
                                highlightbackground=LINE, activestyle="none", exportselection=False)
        for axis, side, fill in (("x", "bottom", "x"), ("y", "right", "y")):
            bar = ttk.Scrollbar(frame, orient="horizontal" if axis == "x" else "vertical",
                                command=getattr(self.files, axis + "view"))
            bar.pack(side=side, fill=fill)
            self.files.configure(**{axis + "scrollcommand": bar.set})
        self.files.pack(fill="both", expand=True)
        self.add(app.paths)

    def add(self, paths):
        known = set(map(os.path.normcase, self.files.get(0, "end")))
        for path in paths:
            if os.path.normcase(path) not in known:
                self.files.insert("end", path)
                known.add(os.path.normcase(path))

    def choose(self):
        self.add(filedialog.askopenfilenames(parent=self, title="Выберите локальные файлы"))

    def remove(self):
        for idx in reversed(self.files.curselection()):
            self.files.delete(idx)

    def start(self):
        note, paths = self.note.get(), self.files.get(0, "end")
        if len(note) > 80:
            messagebox.showinfo("Название", "Используйте до 80 символов.", parent=self)
            return
        self.destroy()
        self.app.capture(paths, note)


class App:
    def __init__(self, root, folder=None):
        self.root = root
        self.folder = folder if folder is not None else core.data_dir()
        self.paths, self.items, self.rows = [], [], []
        self.busy = False
        root.title("Что сломалось?")
        root.configure(bg=PAPER)
        root.geometry("1050x680")
        root.minsize(820, 560)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TEntry", bordercolor="#c6cdd6", lightcolor=PAPER, darkcolor=PAPER, padding=3)
        for axis in ("Vertical", "Horizontal"):
            name = axis + ".TScrollbar"
            style.layout(name, [(axis + ".Scrollbar.trough", {"sticky": "nswe", "children": [
                (axis + ".Scrollbar.thumb", {"sticky": "nswe", "expand": True})]})])
            style.configure(name, troughcolor=BAR, background="#c4ced9", gripcount=0,
                            bordercolor=BAR, lightcolor="#c4ced9", darkcolor="#c4ced9",
                            arrowsize=9, width=9)
            style.map(name, background=[("active", "#8596a7")])
        style.configure("Treeview", rowheight=max(36, int(root.winfo_fpixels("1i") * .33)), font=font(10), background=PAPER,
                        foreground=INK, fieldbackground=PAPER, borderwidth=0, relief="flat")
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.map("Treeview", background=[("selected", "#deecfc")], foreground=[("selected", "#103d6b")])
        style.configure("Treeview.Heading", font=font(9, True), background=BAR, foreground=MUTED,
                        relief="flat", padding=(6, 8), borderwidth=0)
        style.configure("TCombobox", padding=7, arrowsize=14, bordercolor="#c6cdd6",
                        lightcolor=PAPER, darkcolor=PAPER, arrowcolor=MUTED)
        style.map("TCombobox", fieldbackground=[("readonly", PAPER)], background=[("readonly", PAPER)],
                  selectbackground=[("readonly", PAPER)], selectforeground=[("readonly", INK)])
        root.option_add("*TCombobox*Listbox.font", font(10))
        top = tk.Frame(root, bg=PAPER)
        top.pack(fill="x", padx=24, pady=(17, 13))
        label(top, "Сравнение снимков", 17, True).pack(side="left")
        self.new = button(top, "Новый снимок…", lambda: Capture(self), True)
        self.new.pack(side="right")
        self.log = button(top, "Хронология", self.timeline)
        self.log.pack(side="right", padx=10)
        pair = tk.Frame(root, bg=PAPER)
        pair.pack(fill="x", padx=24, pady=(4, 18))
        pair.columnconfigure((0, 2), weight=1, uniform="pair")
        self.first, self.last = (ttk.Combobox(pair, state="readonly", font=font(10)) for _ in range(2))
        for col, box, name in ((0, self.first, "До"), (2, self.last, "После")):
            label(pair, name, 10, True).grid(row=0, column=col, sticky="w", pady=(0, 6))
            box.grid(row=1, column=col, sticky="ew")
            box.bind("<<ComboboxSelected>>", self.compare)
        label(pair, "→", 15, color=MUTED).grid(row=1, column=1, padx=17)
        rule(root)
        tools = tk.Frame(root, bg=PAPER)
        tools.pack(fill="x", padx=24, pady=10)
        self.summary = label(tools, "", 10, True)
        self.summary.pack(side="left")
        self.query = tk.StringVar()
        self.search = ttk.Entry(tools, textvariable=self.query, width=23, font=font())
        self.search.pack(side="right", ipady=3)
        label(tools, "Поиск", color=MUTED).pack(side="right", padx=9)
        self.query.trace_add("write", self.filter)
        root.bind("<Control-f>", lambda e: self.search.focus_set())
        root.bind("<Control-n>", lambda e: self.new.invoke())
        self.search.bind("<Escape>", lambda e: self.query.set(""))
        footer = tk.Frame(root, bg=BAR, padx=24, pady=8)
        footer.pack(side="bottom", fill="x")
        self.status = label(footer, "", 9, color=MUTED)
        self.status.pack(side="left")
        label(footer, "Только просмотр  ·  Без автоматического отката", 9, color=MUTED).pack(side="right")
        details = tk.Frame(root, bg=PAPER, padx=24, pady=12)
        details.pack(side="bottom", fill="x")
        self.head = label(details, "", 12, True)
        self.head.pack(fill="x", pady=(0, 5))
        scroller = ttk.Scrollbar(details)
        self.detail = tk.Text(details, height=5, font=font(10), wrap="word", fg="#344456", bg=PAPER,
                              bd=0, highlightthickness=0, spacing2=2, spacing3=3,
                              yscrollcommand=lambda a, b: auto_scroll(scroller, self.detail, a, b))
        scroller.configure(command=self.detail.yview)
        scroller.pack(side="right", fill="y")
        self.detail.pack(fill="x", expand=True)
        tk.Frame(root, bg=LINE, height=1).pack(side="bottom", fill="x")
        main = tk.Frame(root, bg=PAPER)
        main.pack(fill="both", expand=True, padx=18)
        cols = ("name", "kind", "old", "new")
        self.tree = ttk.Treeview(main, columns=cols, show="headings", selectmode="browse")
        for key, title, width in zip(cols, ("Объект", "Изменение", "До", "После"), (320, 150, 185, 185)):
            self.tree.heading(key, text=title, anchor="w")
            self.tree.column(key, width=width, minwidth=95)
        bar = ttk.Scrollbar(main, command=self.tree.yview)
        bar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=lambda a, b: auto_scroll(bar, self.tree, a, b))
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select)
        self.tree.tag_configure("warning", foreground="#885420")
        self.empty = label(main, "", 12, color=MUTED, justify="center")
        self.refresh()

    def close(self):
        if self.busy:
            messagebox.showinfo("Снимок", "Дождитесь окончания записи.", parent=self.root)
        else:
            self.root.destroy()

    def refresh(self):
        self.items, skipped = core.history(self.folder)
        names = [f"{s['note'] or 'Снимок'}   ·   {stamp(s)}   №{i+1}" for i, s in enumerate(self.items)]
        for box in self.first, self.last:
            box.configure(values=names)
            box.set("")
        n = len(names)
        self.log.configure(state="normal" if n else "disabled")
        self.status.configure(text=f"Локальных снимков: {n}" + (f"    Пропущено: {skipped}" if skipped else ""))
        if n:
            self.paths = list(self.items[-1]["files"])
            self.pair(n-1)
        else:
            self.compare()

    def pair(self, i):
        self.first.current(max(0, i-1))
        self.last.current(i)
        self.compare()

    def timeline(self):
        win = tk.Toplevel(self.root, bg=PAPER)
        win.title("Хронология")
        win.geometry("670x410")
        win.transient(self.root)
        win.grab_set()
        label(win, "Выберите снимок для сравнения с предыдущим", 12, True).pack(anchor="w", padx=18, pady=15)
        table = ttk.Treeview(win, columns=("date", "label", "files"), show="headings", selectmode="browse")
        for key, name, width in (("date", "Дата и время", 185), ("label", "Название", 300), ("files", "Файлов", 80)):
            table.heading(key, text=name, anchor="w")
            table.column(key, width=width)
        for i in reversed(range(len(self.items))):
            s = self.items[i]
            table.insert("", "end", iid=str(i), values=(stamp(s), s["note"] or f"Снимок №{i+1}", len(s["files"])))

        def choose(e=None):
            if table.selection():
                self.pair(int(table.selection()[0]))
                win.destroy()

        self.timeline_apply = button(win, "Сравнить", choose, True)
        self.timeline_apply.pack(side="bottom", anchor="e", padx=16, pady=14)
        scroll = ttk.Scrollbar(win, command=table.yview)
        table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        table.pack(fill="both", expand=True, padx=12)
        table.bind("<Double-1>", choose)
        table.bind("<Return>", choose)
        win.bind("<Escape>", lambda e: win.destroy())
        if self.items:
            table.selection_set(str(len(self.items)-1))
        table.focus_set()
        return table

    def compare(self, event=None):
        i, j = self.first.current(), self.last.current()
        self.rows = []
        self.message = ""
        self.help = ""
        if min(i, j) < 0:
            self.message = "Создайте первый снимок, пока всё работает"
            self.help = "Нажмите «Новый снимок…». При желании добавьте файлы.\nПосле сбоя сделайте ещё один снимок, чтобы увидеть изменения."
        elif i > j:
            self.message = "Выберите более ранний снимок в поле «До»"
        elif i == j:
            s = self.items[i]
            self.message = "Один снимок. Выберите вторую дату для сравнения."
            self.help = "\n".join([f"Сбор: {s['start']} — {s['time']}"] +
                [f"{p}   {core.file_info(f)}" for p, f in s["files"].items()] +
                [f"{k}: {core.setting(k, v)}" for k, v in s["settings"].items()] +
                [s["source"]] + [f"{k}   {v}" for k, v in (s["updates"] or {"": core.UNKNOWN}).items()])
        else:
            self.rows = list(core.compare(self.items[i], self.items[j]))
            self.message = "В доступных данных различий нет"
        self.query.set("")

    def filter(self, *_):
        self.tree.delete(*self.tree.get_children())
        q = self.query.get().strip().casefold()
        count = 0
        for i, row in enumerate(self.rows):
            if q and q not in " ".join((row.name, row.kind, row.old, row.new)).casefold():
                continue
            self.tree.insert("", "end", iid=str(i), values=(" " + Path(row.name).name, row.kind, row.old, row.new),
                             tags=("warning",) if row.kind == core.UNKNOWN else ())
            count += 1
        unknown = sum(r.kind == core.UNKNOWN for r in self.rows)
        scope = sum(r.kind == core.SCOPE for r in self.rows)
        text = f"Изменений: {len(self.rows)-unknown-scope}"
        if unknown:
            text += f"    Нет данных: {unknown}"
        if scope:
            text += f"    Состав файлов: {scope}"
        self.summary.configure(text=f"Найдено: {count}" if q else text)
        if count:
            self.empty.place_forget()
            self.tree.selection_set(self.tree.get_children()[0])
            self.select()
        else:
            self.empty.configure(text="Ничего не найдено" if q else self.message)
            self.empty.place(relx=.5, rely=.56, anchor="center")
            self.head.configure(text="Сведения о снимке" if self.items and self.help else "Как сравнивать снимки")
            readonly(self.detail, self.help or "Сравните состояние до и после сбоя. Совпадение по времени не доказывает причину.")

    def select(self, event=None):
        if not self.tree.selection():
            return
        row = self.rows[int(self.tree.selection()[0])]
        self.head.configure(text=row.name if len(row.name) <= 65 else "Сведения об изменении")
        prefix = row.name + "\n" if len(row.name) > 65 else ""
        readonly(self.detail, f"{prefix}До: {row.old}      После: {row.new}\n\n{row.advice}\n{row.extra}".strip())

    def capture(self, paths, note):
        if self.busy:
            return
        self.busy = True
        self.new.configure(state="disabled")
        self.status.configure(text="Чтение файлов и параметров системы…")
        result = queue.Queue()

        def worker():
            try:
                core.save(self.folder, core.snapshot(paths, note))
                result.put(None)
            except Exception as error:
                result.put(str(error) or "Не удалось создать снимок")

        def finish():
            if result.empty():
                self.root.after(70, finish)
                return
            self.busy = False
            self.new.configure(state="normal")
            error = result.get()
            if error:
                self.status.configure(text="Ошибка записи")
                messagebox.showerror("Снимок", error, parent=self.root)
            else:
                try:
                    self.refresh()
                except OSError as error:
                    self.status.configure(text="История недоступна")
                    messagebox.showerror("Чтение истории", str(error), parent=self.root)

        threading.Thread(target=worker, daemon=True).start()
        finish()


def main():
    root = tk.Tk()
    try:
        App(root)
    except OSError as error:
        messagebox.showerror("Хранилище недоступно", str(error), parent=root)
        root.destroy()
        return
    root.mainloop()
