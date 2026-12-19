"""Local snapshot format, compatibility reader and comparison rules."""
import hashlib
import json
import os
import platform
import re
import stat
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .collectors import collect


def data_dir():
    override = os.getenv("WHATBROKE_DATA")
    if override:
        return Path(override).expanduser().absolute()
    if os.name == "nt":
        return Path(os.environ["LOCALAPPDATA"]) / "WhatBroke/snapshots"
    if platform.system() == "Darwin":
        return Path.home() / "Library/Application Support/WhatBroke/snapshots"
    return Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state") / "whatbroke/snapshots"


def now():
    return datetime.now(timezone.utc).isoformat()


def read_file(path):
    p = Path(path)
    try:
        if not p.is_absolute() or ".." in p.parts:
            raise ValueError
        if os.name == "nt":
            import ctypes
            if (not re.fullmatch("[A-Za-z]:", p.drive) or ":" in str(p)[2:]
                    or ctypes.windll.kernel32.GetDriveTypeW(p.anchor) != 3):
                raise ValueError
        for part in [*reversed(p.parents), p]:
            info = part.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x141400:
                raise ValueError
        if not stat.S_ISREG(info.st_mode):
            raise ValueError
        with p.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            end = os.fstat(stream.fileno())
        if any((x.st_size, x.st_mtime_ns, x.st_ino) !=
               (info.st_size, info.st_mtime_ns, info.st_ino) for x in (end, p.lstat())):
            raise ValueError
        return {"state": "present", "bytes": info.st_size, "hash": digest,
                "mtime": datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat()}
    except FileNotFoundError:
        return {"state": "missing"}
    except (OSError, ValueError, OverflowError):
        return {"state": "unknown"}


def snapshot(paths, note):
    start = now()
    files = {str(p): read_file(p) for p in dict.fromkeys(map(Path, paths))}
    settings, source, updates = collect()
    return dict(version=2, os=platform.system(), start=start, time=now(), note=note.strip()[:80],
                files=files, settings=settings, source=source, updates=updates)


def save(folder, item):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = folder / (uuid.uuid4().hex + ".json")
    with tempfile.NamedTemporaryFile(dir=folder, delete=False, encoding="utf-8", mode="w") as f:
        tmp = Path(f.name)
        try:
            json.dump(item, f, ensure_ascii=True)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


def legacy(item):
    files = {}
    for f in item["Files"]:
        files[f["Path"]] = dict(state=f["State"].lower(), bytes=f["Bytes"],
                                hash=f["Hash"].lower(), mtime=f["Modified"])
    return dict(version=2, os="Windows", note=item["Note"], time=item["Time"], start=item["Start"],
                files=files, settings={s["Name"]: s["Value"] for s in item["Settings"]},
                source="Windows KB", updates=({k: "Установлено" for k in item["Updates"]}
                                              if item["UpdateStatus"] == "OK" else None))


def parse(item):
    if item.get("Version") == 1:
        item = legacy(item)
    if item["version"] != 2 or item["os"] not in ("Windows", "Darwin", "Linux"):
        raise ValueError
    for key in ("start", "time"):
        timestamp = datetime.fromisoformat(item[key])
        timestamp.astimezone()
        if timestamp.tzinfo is None:
            raise ValueError
    for key in ("note", "source"):
        if not isinstance(item[key], str):
            raise ValueError
    if len(item["note"]) > 1024 or "\x00" in item["note"]:
        raise ValueError
    for key in ("settings", "updates"):
        values = item[key]
        if key == "updates" and values is None:
            continue
        if not isinstance(values, dict) or (key == "updates" and not values):
            raise ValueError
        for value in values.values():
            if not isinstance(value, str) and not (key == "settings" and value is None):
                raise ValueError
    for path, f in item["files"].items():
        if not path or f["state"] not in ("present", "unknown", "missing"):
            raise ValueError
        if f["state"] == "present":
            if not re.fullmatch("[a-f0-9]{64}", f["hash"]) or not isinstance(f["bytes"], int):
                raise ValueError
            datetime.fromisoformat(f["mtime"])
    return item


def history(folder):
    items, skipped = [], 0
    if folder.exists():
        for path in folder.iterdir():
            if path.suffix != ".json" or path.is_symlink() or not path.is_file():
                continue
            try:
                item = parse(json.loads(path.read_text(encoding="utf-8-sig")))
                if item["os"] != platform.system():
                    raise ValueError
                items.append(item)
            except (OSError, KeyError, TypeError, ValueError, AttributeError, RecursionError, OverflowError):
                skipped += 1
    return sorted(items, key=lambda s: datetime.fromisoformat(s["time"])), skipped


@dataclass(frozen=True)
class Row:
    name: str
    kind: str
    old: str
    new: str
    advice: str
    extra: str = ""


UNKNOWN = "Нет данных"
SCOPE = "Состав файлов"
CHECK = "Повторите сбор с доступным источником. По этим данным нельзя судить об изменении."


def file_value(f):
    if not f:
        return "Не отслеживался"
    if f["state"] == "missing":
        return "Отсутствует"
    if f["state"] == "unknown":
        return UNKNOWN
    return f"{f['bytes']:,} Б".replace(",", " ") + "   " + f["hash"][:8]


def file_info(f):
    if not f or f["state"] != "present":
        return file_value(f)
    return f"{f['mtime']}   SHA-256  {f['hash']}"


def setting(name, value):
    if value is None:
        return UNKNOWN
    if name.startswith("Windows") or name == "Swappiness":
        return value
    return {"0": "Выкл.", "1": "Вкл.", "true": "Вкл.", "false": "Выкл."}.get(value, value)


def compare(a, b):
    for path in sorted(a["files"].keys() | b["files"].keys()):
        x, y = a["files"].get(path), b["files"].get(path)
        if not x or not y:
            kind, plan = SCOPE, "Набор наблюдения изменился. Сравните два снимка с одинаковым набором файлов."
        elif "unknown" in (x["state"], y["state"]):
            kind, plan = UNKNOWN, CHECK
        elif x["state"] != y["state"] or x.get("hash") != y.get("hash"):
            kind = ("Появился" if x["state"] == "missing" else
                    "Исчез" if y["state"] == "missing" else "Содержимое")
            plan = ("Проверьте, кто создал файл. Проведите тест без него в копии рабочей папки."
                    if kind == "Появился" else
                    "Сравните SHA-256 резервной копии со старым хешем. Проверьте копию отдельно, сохранив текущую версию.")
        elif x["state"] == "present" and datetime.fromisoformat(x["mtime"]) != datetime.fromisoformat(y["mtime"]):
            kind, plan = "Только дата", "Содержимое совпадает. Возвращать файл по этому признаку не требуется."
        else:
            continue
        yield Row(path, kind, file_value(x), file_value(y), plan,
                  f"До: {file_info(x)}\nПосле: {file_info(y)}")
    for name in sorted(a["settings"].keys() | b["settings"].keys()):
        x, y = a["settings"].get(name), b["settings"].get(name)
        if x is None or y is None:
            kind, plan = UNKNOWN, CHECK
        elif x == y:
            continue
        else:
            kind = "Параметр"
            plan = f"Запишите текущее значение. Если параметр связан со сбоем, проверьте прежнее значение «{setting(name, x)}»."
            if "прокси" in name.lower():
                plan = ("Если пропал доступ к сети, проверьте параметры прокси. "
                        f"До сбоя было «{setting(name, x)}». На рабочем ПК согласуйте изменения с администратором.")
            if name.startswith(("Windows", "macOS", "Сборка", "Ядро", "Пересылка", "Swappiness")):
                plan = "Сверьте дату изменения с журналом системы. Не меняйте системные значения только по совпадению времени."
        yield Row(name, kind, setting(name, x), setting(name, y), plan)
    left, right = a["updates"], b["updates"]
    if not left or not right or a["source"] != b["source"]:
        yield Row("Обновления", UNKNOWN, a["source"] if left else UNKNOWN,
                  b["source"] if right else UNKNOWN, CHECK)
        return
    for name in sorted(left.keys() | right.keys()):
        if left.get(name) != right.get(name):
            yield Row(name, "Обновление", left.get(name, "Нет в списке"), right.get(name, "Нет в списке"),
                      "Сверьте журнал установки с моментом сбоя. Отсутствие записи не доказывает удаление. Проверьте известные проблемы версии.",
                      b["source"])
