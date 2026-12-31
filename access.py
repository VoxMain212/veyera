"""Generate reviewable admin commands. The desktop never runs as root."""

import re
import shlex
import subprocess
from pathlib import Path

CONF = "/etc/veyera-access.conf"
SERVICE = "veyera-access.service"
DAEMON = "veyera-clamd.service"
STOP = f"sudo systemctl disable --now {SERVICE} && sudo systemctl stop {DAEMON}"


def active():
    try:
        return all(
            subprocess.run(
                ["systemctl", "is-active", "--quiet", service],
                capture_output=True,
                timeout=3,
            ).returncode
            == 0
            for service in (SERVICE, DAEMON)
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


def binary(name):
    for base in ("/usr/sbin", "/usr/bin"):
        path = Path(base) / name
        if path.is_file():
            return str(path)
    raise ValueError(f"Установите {name}")


def templates(folders):
    if not folders or any(
        not re.fullmatch(r"/home/[\w.-]+/(?:[\w.+-]+/)*[\w.+-]+", f)
        or Path(f).resolve() != Path(f)
        or not Path(f).is_dir()
        or not Path(f).is_relative_to(Path.home())
        or Path(f) == Path.home()
        for f in folders
    ):
        raise ValueError(
            "Для системной защиты выберите папки внутри /home без пробелов и ссылок"
        )
    include = "".join("OnAccessIncludePath " + f + "\n" for f in folders)
    config = f"""LocalSocket /run/veyera-clamd/clamd.sock
LocalSocketMode 600
FixStaleSocket yes
User clamav
MaxThreads 2
MaxFileSize 512M
MaxScanSize 1536M
OnAccessExcludeUname clamav
OnAccessPrevention yes
OnAccessDenyOnError no
OnAccessMaxFileSize 512M
{include}"""
    daemon = f"""[Unit]
Description=Veyera private ClamAV engine
StopWhenUnneeded=yes
[Service]
User=clamav
RuntimeDirectory=veyera-clamd
RuntimeDirectoryMode=0700
ExecStart={binary("clamd")} --foreground --config-file={CONF}
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
PrivateTmp=yes
"""
    service = f"""[Unit]
Description=Veyera on-access protection
Requires={DAEMON}
After={DAEMON}
[Service]
ExecStart={binary("clamonacc")} --foreground --fdpass --wait --ping=60:2 --config-file={CONF}
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
[Install]
WantedBy=multi-user.target
"""
    return {
        CONF: config,
        "/etc/systemd/system/" + DAEMON: daemon,
        "/etc/systemd/system/" + SERVICE: service,
    }


def commands(folders):
    lines = [
        f"printf %s {shlex.quote(content)} | sudo tee {path} >/dev/null"
        for path, content in templates(folders).items()
    ]
    return " &&\n".join(
        [
            *lines,
            "sudo systemctl daemon-reload",
            f"sudo systemctl enable --now {SERVICE}",
        ]
    )


def switch(enable, folders):
    """Only request Polkit for fixed system files and service names."""

    def authorize(args, content=None):
        subprocess.run(
            ["/usr/bin/pkexec", "--disable-internal-agent", *args],
            input=content,
            text=True,
            stdout=subprocess.DEVNULL,
            check=True,
            timeout=180,
        )

    ctl = "/usr/bin/systemctl"
    if not enable:
        authorize([ctl, "disable", "--now", SERVICE])
        authorize([ctl, "stop", DAEMON])
        return
    if active():
        raise ValueError("Сначала отключите защиту")
    for name, content in templates(folders).items():
        target = Path(name)
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError("Недопустимый путь конфигурации")
        if not target.exists() or target.read_text() != content:
            authorize(["/usr/bin/tee", name], content)
    authorize([ctl, "daemon-reload"])
    authorize([ctl, "enable", "--now", SERVICE])


if __name__ == "__main__":
    import sys

    if sys.argv[1] not in ("on", "off"):
        sys.exit(2)
    try:
        switch(sys.argv[1] == "on", sys.argv[2:])
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(str(err), file=sys.stderr)
        sys.exit(1)
