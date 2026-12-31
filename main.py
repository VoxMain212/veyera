import datetime as dt
import os
import re
import subprocess as sp
import sys
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QProcess, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

import access
import engine as e
import events
import guard
import health
import localize
import power
import preferences as pref
import security
import tray
import update

BASE = Path(__file__).resolve().parent


def report():
    files = sorted(e.LEGACY.glob("*-full.log"))
    if not files:
        return {}
    f = files[-1]
    with f.open("rb") as stream:
        stream.seek(max(0, f.stat().st_size - 8192))
        tail = stream.read().decode(errors="replace")

    def number(tag):
        m = re.search("^" + tag + r": (\d+)", tail, re.M)
        return int(m[1]) if m else None

    n = number("Infected files")
    return dict(
        title="Полная проверка · ClamView",
        date=dt.datetime.fromtimestamp(f.stat().st_mtime).strftime("%d.%m.%Y  %H:%M"),
        status="Нет сводки"
        if n is None
        else "Обнаружения"
        if n
        else "Есть пропуски"
        if number("Total errors")
        else "Угроз не найдено",
        count=number("Scanned files") or 0,
        log=str(f),
        hits=[],
        errors=number("Total errors") or 0,
    )


def enabled(unit):
    return (
        sp.run(["systemctl", "is-active", "--quiet", unit], check=False).returncode == 0
    )


def schedule(hour, days, minute):
    folder = e.HOME / ".config/systemd/user"
    folder.mkdir(parents=True, exist_ok=True)
    name = "veyra-quick"
    if hour < 0:
        res = e.ctl("disable", "--now", name + ".timer")
        if res.returncode:
            raise RuntimeError(res.stderr)
        return
    calendar = health.calendar(days, hour, minute)
    path = str(BASE / "engine.py")
    if any(c in path for c in '"%$\\\n'):
        raise ValueError("Установите Veyera в каталог без спецсимволов")
    (folder / (name + ".service")).write_text(
        f'[Unit]\nDescription=Veyera quick scan\n[Service]\nType=exec\nSlice=veyra.slice\nIOSchedulingClass=idle\nExecStart=/usr/bin/python3 "{path}" quick\n'
    )
    (folder / (name + ".timer")).write_text(
        f"[Unit]\nDescription=Veyera daily scan\n[Timer]\nOnCalendar={calendar}\nPersistent=true\n[Install]\nWantedBy=timers.target\n"
    )
    for args in [
        ("daemon-reload",),
        ("enable", name + ".timer"),
        ("restart", name + ".timer"),
    ]:
        res = e.ctl(*args)
        if res.returncode:
            raise RuntimeError(res.stderr)
    e.write(e.ROOT / "hour.json", hour)
    pref.put("days", days)
    pref.put("minute", minute)


class Backend(QObject):
    changed = Signal()
    message = Signal(str)

    def __init__(self):
        super().__init__()
        self.data = dict(
            game=False,
            manual=False,
            detected=False,
            smart=True,
            tray=True,
            usb="ask",
            pending=[],
            devices=[],
            exclude=[],
            ram=0,
            game_auto=True,
            profile=-1,
            monitor=False,
            waiting=0,
            download=False,
            reports=[],
            hits=[],
            vault=[],
            current={},
            busy=False,
            hour=-1,
            db="—",
            version="ClamAV",
            valid=False,
            auto=False,
        )
        self.task = None
        self.last = -100
        self.refresh()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2500 if self.data.get("busy") else 15000)

    @Property("QVariantMap", notify=changed)
    def state(self):
        return (
            localize.state(self.data)
            if self.data.get("language") == "en"
            else self.data
        )

    @Slot()
    def refresh(self):
        try:
            if time.monotonic() - self.last > 45 or not self.data:
                self.last = time.monotonic()
                self.access = access.active()
                self.auto = enabled("clamav-freshclam.service")
                self.hour = (
                    e.read(e.ROOT / "hour.json", 0)
                    if e.ctl("is-active", "--quiet", "veyra-quick.timer").returncode
                    == 0
                    else -1
                )
                self.ver = "Нет ClamAV"
                self.db = "Нет баз"
                self.valid = False
                if Path("/usr/bin/clamscan").exists():
                    v = (
                        sp.check_output(
                            ["/usr/bin/clamscan", "--version"],
                            text=True,
                            env=dict(os.environ, LC_ALL="C"),
                            timeout=5,
                        )
                        .strip()
                        .split("/")
                    )
                    self.ver = v[0]
                    if len(v) > 2 and v[1].isdigit():
                        stamp = dt.datetime.fromtimestamp(
                            time.mktime(time.strptime(v[2], "%a %b %d %H:%M:%S %Y"))
                        )
                        self.db = stamp.strftime("%d.%m.%Y · %H:%M")
                        self.valid = abs(
                            (dt.datetime.now() - stamp).total_seconds()
                        ) < 172800 and all(
                            any(Path("/var/lib/clamav").glob(n + ".c[lv]d"))
                            for n in ("main", "daily", "bytecode")
                        )
            legacy = e.legacy()
            service = ""
            if not legacy:
                for unit in (
                    "veyra-scan.service",
                    "veyra-quick.service",
                    "veyra-usb.service",
                ):
                    if e.ctl("is-active", "--quiet", unit).returncode == 0:
                        service = unit
                        break
            monitor = e.ctl("is-active", "--quiet", guard.UNIT).returncode == 0
            status = e.read(guard.STATE, {}) if monitor else {}
            down = bool(status.get("scanning")) and not service
            running = legacy or bool(service) or down
            self.service = service
            current = e.read(e.CURRENT, {}) if (service or down) else {}
            if current:
                try:
                    started = current.get(
                        "started", e.CURRENT.stat().st_mtime - current.get("seconds", 0)
                    )
                    current["elapsed"] = max(0, int(time.time() - started))
                except OSError:
                    pass
            options = {
                key: pref.get(key)
                for key in pref.DEFAULTS
                if key not in ("startup_snapshot", "system_snapshot")
            }
            directory = pref.ROOT / "activity"
            revision = directory.stat().st_mtime_ns if directory.exists() else 0
            if (
                self.data.get("revision") != revision
                or self.data.get("read_until") != options["read_until"]
            ):
                self.activity = security.journal()
            sample = power.resources() if running else None
            previous = getattr(self, "sample", None)
            self.sample = sample
            cpu = (
                max(
                    0,
                    round(
                        (sample[1] - previous[1])
                        / max(1, (sample[0] - previous[0]) * 10000)
                    ),
                )
                if sample and previous
                else None
            )
            options.update(
                build=update.VERSION,
                batteryPaused=power.battery_pause(),
                metrics=(
                    f"CPU {cpu if cpu is not None else '…'}%   ·   RAM {sample[2]} MiB"
                    if sample
                    else ""
                ),
                revision=revision,
                activity=self.activity,
                unread=sum(r["unread"] for r in self.activity),
                work=self.task is not None,
            )
            state = e.read(events.STATE, {})
            dismissed = e.read(e.ROOT / "dismissed.json", [])
            saved = e.pending()
            options.update(
                onAccess=self.access,
                failedFolders=status.get("failed", 0),
                watched=status.get("watched", 0),
                resume=e.TITLES.get(saved.get("mode"), ""),
                resumePath=saved["paths"][0]
                if saved.get("mode") == "custom" and saved["paths"]
                else "",
                manual=power.GAME.exists(),
                detected=power.automatic(),
                ram=power.ram(),
                gameInstalled=Path("/usr/bin/gamemoded").exists(),
                trayAvailable=QSystemTrayIcon.isSystemTrayAvailable(),
                pending=[
                    {"id": k, "path": p}
                    for k, p in state.get("pending", {}).items()
                    if k not in dismissed
                    and state.get("usb") == options["usb"] == "ask"
                ],
                devices=[
                    {"id": k, "path": p} for k, p in state.get("devices", {}).items()
                ]
                if options["usb"] != "off"
                else [],
            )
            if (
                not running
                and all(self.data.get(k) == v for k, v in options.items())
                and self.data.get("monitor") == monitor
                and self.data.get("waiting") == status.get("waiting", 0)
                and self.data.get("game") == power.paused()
                and self.data.get("profile") == power.current()
                and self.data.get("mtime") == e.REPORTS.stat().st_mtime_ns
                and self.data.get("busy") is False
                and self.data.get("auto") == self.auto
                and self.data.get("hour") == self.hour
                and self.data.get("db") == self.db
                and self.last + 4 < time.monotonic()
                and self.timer.interval() == 15000
            ):
                return
            self.records = []
            for p in sorted(e.REPORTS.glob("*.json"), reverse=True)[:100]:
                r = e.read(p)
                if r:
                    self.records.append(dict(e.display_report(r), log=str(p)))
            old = report()
            if old and not legacy:
                self.records.append(old)
            hits = []
            ask = {}
            answered = e.read(e.ROOT / "answers.json", [])
            for row in self.records:
                if row.get("mode") == "vault":
                    continue
                for hit in row["hits"]:
                    if hit not in hits and Path(hit["path"]).is_file():
                        hits.append(hit)
                        if (
                            hit.get("ask")
                            and not ask
                            and row["key"] + hit["path"] not in answered
                        ):
                            try:
                                if e.identity(Path(hit["path"])) == hit.get("identity"):
                                    ask = dict(
                                        path=hit["path"],
                                        key=row["key"] + hit["path"],
                                        signature=hit["signature"],
                                    )
                            except (OSError, ValueError):
                                pass
            vault = [
                e.read(p) for p in e.VAULT.glob("*.json") if p.with_suffix("").exists()
            ]
            data = dict(
                **options,
                game=power.paused(),
                profile=power.current(),
                monitor=monitor,
                waiting=status.get("waiting", 0),
                download=down,
                mtime=e.REPORTS.stat().st_mtime_ns,
                busy=running,
                legacy=legacy,
                version=self.ver,
                db=self.db,
                auto=self.auto,
                hour=self.hour,
                valid=self.valid,
                reports=self.records,
                hits=hits,
                ask=ask,
                vault=[v for v in vault if v],
                current=current,
            )
            if data != self.data:
                self.data = data
                self.changed.emit()
            if hasattr(self, "timer"):
                self.timer.setInterval(2500 if running else 15000)
        except Exception as exc:
            self.notify(str(exc))

    def notify(self, msg):
        self.message.emit(
            localize.text(msg) if self.data.get("language") == "en" else msg
        )

    def background(self, kind, args):
        if self.task is not None:
            raise ValueError("Дождитесь завершения операции")
        process = QProcess(self)
        self.task = process

        def finish(code):
            if self.task is not process:
                return
            self.task = None
            if kind in ("health", "audit"):
                msg = (
                    "Результат в разделе «События»"
                    if code == 0
                    else "Не удалось выполнить диагностику"
                )
            elif kind == "vt":
                url = bytes(process.readAllStandardOutput()).decode().strip()
                if (
                    code == 0
                    and re.fullmatch(
                        r"https://www[.]virustotal[.]com/gui/file/[a-f0-9]{64}", url
                    )
                    and QDesktopServices.openUrl(QUrl(url))
                ):
                    msg = "Открыт поиск по SHA-256 в VirusTotal"
                else:
                    msg = "Не удалось вычислить хеш или открыть браузер"
            else:
                msg = (
                    "Команда выполнена. Проверьте состояние служб."
                    if code == 0
                    else "Отмена или ошибка настройки. Проверьте Polkit, пути и журнал служб."
                )
            if kind not in ("health", "audit"):
                security.record(msg, kind="settings")
            self.notify(msg)
            process.deleteLater()
            self.last = -100
            self.refresh()

        process.finished.connect(lambda code, status: finish(code))
        process.errorOccurred.connect(
            lambda err: finish(1) if err == QProcess.FailedToStart else None
        )
        process.start("/usr/bin/python3", args)

    @Slot(str, str)
    def action(self, op, arg):
        try:
            if op == "language" and arg in ("ru", "en"):
                pref.put("language", arg)
            elif op == "welcome":
                pref.put("welcome", False)
                if (
                    not events.STATE.exists()
                    or e.ctl("is-active", "--quiet", events.UNIT).returncode
                ):
                    events.configure()
            elif op == "check":
                self.background("audit", [str(BASE / "update.py"), "--manual"])
            elif op == "project":
                QDesktopServices.openUrl(QUrl("https://github.com/VoxMain212/veyera"))
            elif op == "audit" and arg in (
                "system",
                "processes",
                "packages",
                "updates",
            ):
                self.background("audit", [str(BASE / "audit.py"), arg])
            elif op == "rule":
                self.background(
                    "audit", [str(BASE / "audit.py"), "rule", QUrl(arg).toLocalFile()]
                )
            elif op == "watch_system":
                pref.put("watch_system", arg == "on")
                if arg != "on":
                    pref.put("system_snapshot", {})
            elif op == "yara_off":
                pref.put("yara", False)
            elif op == "health":
                self.background("health", [str(BASE / "health.py")])
            elif op == "read":
                if self.activity:
                    pref.put("read_until", self.activity[0]["key"])
            elif op == "answer":
                asked = self.data.get("ask", {})
                if not asked or arg != asked["key"]:
                    raise ValueError("Запрос изменился")
                answers = e.read(e.ROOT / "answers.json", [])
                e.write(e.ROOT / "answers.json", (answers + [arg])[-1000:])
                security.record("Файл оставлен на месте", asked["path"])
            elif op == "reaction":
                pref.put("reaction", arg)
            elif op == "vt":
                path = QUrl(arg).toLocalFile()
                if not path:
                    raise ValueError("Выберите локальный файл")
                self.background("vt", [str(BASE / "security.py"), path])
            elif op == "polkit":
                if arg not in ("on", "off"):
                    raise ValueError("Неизвестный режим")
                folders = pref.get("folders")
                if arg == "on":
                    access.templates(folders)
                self.background("polkit", [str(BASE / "access.py"), arg, *folders])
            elif op in (
                "smart",
                "tray",
                "game_auto",
                "startup",
                "analysis",
                "burst",
                "light",
                "updates",
                "adaptive",
                "battery",
                "extended",
            ):
                if op == "startup" and arg == "off":
                    pref.put("startup_snapshot", {})
                pref.put(op, arg == "on")
                if op == "game_auto" and arg != "on":
                    power.AUTO.unlink(missing_ok=True)
            elif op == "usb":
                pref.put("usb", arg)
            elif op in ("usb_start", "usb_ignore"):
                if op == "usb_start":
                    if self.data["busy"] or power.paused():
                        raise ValueError(
                            "Дождитесь окончания проверки или снимите паузу"
                        )
                    device = next(
                        (d for d in self.data["devices"] if d["id"] == arg), None
                    )
                    if not device:
                        raise ValueError("Накопитель недоступен")
                    events.launch(arg, device["path"])
                old = e.read(e.ROOT / "dismissed.json", [])
                e.write(
                    e.ROOT / "dismissed.json", list(dict.fromkeys(old + [arg]))[-128:]
                )
            elif op == "ram":
                if self.data["busy"]:
                    raise ValueError("Меняйте лимит памяти после завершения проверки")
                power.memory(int(arg))
            elif op in ("add", "remove"):
                pref.exception(
                    QUrl(arg).toLocalFile() if op == "add" else arg, op == "add"
                )
            elif op == "game":
                if power.automatic() and not power.GAME.exists() and arg == "off":
                    raise ValueError(
                        "Обнаружена игра. Автоматическую паузу можно отключить в настройках."
                    )
                power.game(arg == "on")
            elif op == "profile":
                power.profile(int(arg))
            elif op in ("folder_add", "folder_remove"):
                guard.change_folder(
                    QUrl(arg).toLocalFile() if op == "folder_add" else arg,
                    op == "folder_add",
                )
            elif op == "recursive":
                pref.put("recursive", arg == "on")
            elif op == "access":
                command = (
                    access.STOP
                    if arg == "off"
                    else access.commands(pref.get("folders"))
                )
                QGuiApplication.clipboard().setText(command)
                self.notify(
                    "Команда скопирована. Проверьте её перед запуском в терминале."
                )
                return
            elif op == "launch":
                if self.data.get("busy") or power.paused():
                    raise ValueError(
                        "Дождитесь окончания проверки и отключите игровой режим"
                    )
                if not any(
                    r.get("key") == arg and r.get("appimage") for r in self.records
                ):
                    raise ValueError("Сначала проверьте AppImage")
                sp.Popen(
                    ["/usr/bin/python3", str(BASE / "appimage.py"), arg],
                    start_new_session=True,
                )
            elif op == "purge":
                if self.data.get("busy"):
                    raise ValueError("Дождитесь завершения проверки")
                e.purge(arg)
                security.record("Файл удалён из карантина", arg, "vault")
            elif op == "guard":
                guard.configure(arg == "on")
            elif op == "discard":
                if self.data.get("busy"):
                    raise ValueError("Уже идёт проверка")
                try:
                    e.run("discard", [])
                except SystemExit:
                    raise ValueError("Уже идёт проверка")
            elif op in (
                "quick",
                "custom",
                "full",
                "retry",
                "resume",
                "vault",
                "appimage",
            ):
                if power.paused():
                    raise ValueError("Отключите игровой режим для запуска проверки")
                if not Path("/usr/bin/clamscan").exists():
                    raise ValueError("Установите ClamAV")
                if self.data.get("busy"):
                    raise ValueError("Уже идёт проверка")
                if op == "vault":
                    paths = [arg]
                elif op == "retry":
                    report = next((r for r in self.records if r.get("key") == arg), {})
                    paths = [
                        p
                        for p in report.get("retry", [])
                        if Path(p).is_file() and not Path(p).is_symlink()
                    ]
                    if not paths:
                        raise ValueError("Исходные файлы больше недоступны")
                else:
                    paths = [QUrl(arg).toLocalFile()] if arg else []
                if op == "resume":
                    saved = e.pending()
                    if not saved:
                        raise ValueError("Нет незавершённой проверки")
                    e.targets(saved["mode"], saved["paths"])
                else:
                    if op in e.MANUAL and e.pending():
                        raise ValueError(
                            "На вкладке «Проверка» продолжите или сбросьте сохранённую проверку"
                        )
                    e.targets(op, paths)
                res = sp.run(
                    [
                        "systemd-run",
                        "--user",
                        "--collect",
                        "--unit=veyra-scan",
                        "--slice=veyra.slice",
                        "--property=IOSchedulingClass=idle",
                        "--property=TimeoutStopSec=15s",
                        "--",
                        "/usr/bin/python3",
                        str(BASE / "engine.py"),
                        "--manual",
                        op,
                        *paths,
                    ],
                    capture_output=True,
                    text=True,
                )
                if res.returncode:
                    raise RuntimeError(res.stderr)
            elif op == "stop" and self.service:
                stopped = e.ctl("stop", "--no-block", self.service)
                if stopped.returncode:
                    raise RuntimeError(stopped.stderr)
            elif op == "refresh":
                self.last = -100
                self.refresh()
                self.notify(
                    "FreshClam работает" if self.auto else "Проверьте службу FreshClam"
                )
                return
            elif op == "schedule":
                hour, minute, days = arg.split("|")
                schedule(int(hour), [int(d) for d in days.split(",") if d], int(minute))
            elif op == "isolate":
                hit = next((x for x in self.data["hits"] if x["path"] == arg), None)
                if hit is None:
                    raise ValueError("Проверьте файл заново")
                e.isolate(hit)
                security.record("Файл изолирован", arg, "vault")
            elif op == "restore":
                if self.data.get("busy"):
                    raise ValueError("Дождитесь завершения проверки")
                e.restore(arg)
                security.record("Файл восстановлен", arg, "vault")
            elif op == "report":
                QDesktopServices.openUrl(
                    QUrl.fromLocalFile(self.records[int(arg)]["log"])
                )
            elif op == "legacy":
                logs = sorted(e.LEGACY.glob("*-full.log"))
                if logs:
                    QDesktopServices.openUrl(QUrl.fromLocalFile(str(logs[-1])))
            elif op == "logs":
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(e.REPORTS)))
            elif op == "copy":
                QGuiApplication.clipboard().setText(
                    "sudo systemctl enable --now clamav-freshclam.service"
                )
                self.notify("Команда скопирована")
            self.last = -100
            self.refresh()
        except Exception as exc:
            self.notify(str(exc))


if __name__ == "__main__":
    import locale

    locale.setlocale(locale.LC_TIME, "C")
    e.setup()
    app = QApplication(sys.argv)
    app.setApplicationName("Veyera")
    instance = tray.Instance()
    if "--preview" not in sys.argv and not instance.first():
        sys.exit(0)
    app.setDesktopFileName("io.github.VoxMain212.Veyra")
    app.setWindowIcon(QIcon(str(BASE / "icons/logo.svg")))
    ui = QQmlApplicationEngine()
    api = Backend()
    api.setParent(app)
    ui.rootContext().setContextProperty("api", api)
    ui.load(str(BASE / "Main.qml"))
    if not ui.rootObjects():
        sys.exit(1)
    if "--preview" not in sys.argv:
        desktop_tray = tray.Tray(ui.rootObjects()[0], api, instance)
    if "--preview" in sys.argv:
        ui.rootObjects()[0].setProperty("page", int(os.environ.get("VEYRA_PAGE", "0")))

        def save():
            QQuickWindow.grabWindow(ui.rootObjects()[0]).save(sys.argv[-1])
            app.quit()

        QTimer.singleShot(800, save)
    exit_code = app.exec()
    del ui
    sys.exit(exit_code)
