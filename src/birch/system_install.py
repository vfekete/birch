"""Packaged binary only: installs itself for the current user and registers with the desktop.

On start, a packaged Birch copies itself to ~/.local/bin/birch and writes a
desktop entry, icons and the .birch file type into ~/.local/share — unless the
same or a newer version is installed already. No root, no Qt (it runs before
Qt loads); every step is best-effort and never stops the app (see
docs/comments-details.md [15]).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from birch import APP_NAME, __version__

APP_ID = "birch"  # file names: birch.desktop, birch.png, ~/.local/bin/birch
MIME_TYPE = "application/x-birch"
MIME_ICON = "application-x-birch"
FILE_PATTERN = "*.birch"
VERSION_KEY = "X-AppVersion"  # desktop-entry key holding the installed version
SKIP_ENV = "BIRCH_NO_SYSTEM_INSTALL"  # set to 1 to run a packaged binary without installing it


@dataclass(frozen=True)
class InstallPaths:
    binary: Path
    desktop_file: Path
    app_icon: Path
    mime_icon: Path
    mime_package: Path

    @classmethod
    def for_user(cls, environ: dict[str, str] | None = None) -> InstallPaths:
        environ = os.environ if environ is None else environ
        home = Path(environ.get("HOME") or Path.home())
        data = Path(environ.get("XDG_DATA_HOME") or home / ".local" / "share")
        icons = data / "icons" / "hicolor" / "256x256"
        return cls(
            binary=home / ".local" / "bin" / APP_ID,
            desktop_file=data / "applications" / f"{APP_ID}.desktop",
            app_icon=icons / "apps" / f"{APP_ID}.png",
            mime_icon=icons / "mimetypes" / f"{MIME_ICON}.png",
            mime_package=data / "mime" / "packages" / f"{APP_ID}.xml",
        )

    @property
    def data_home(self) -> Path:
        return self.desktop_file.parent.parent

    def all_files(self) -> tuple[Path, ...]:
        return (self.binary, self.desktop_file, self.app_icon, self.mime_icon, self.mime_package)


def parse_version(text: str) -> tuple[int, ...]:
    """'1.10.2' → (1, 10, 2); only each part's leading digits count ('0rc1' → 0)."""
    parts = []
    for part in text.strip().split("."):
        digits = re.match(r"\d*", part).group()
        parts.append(int(digits) if digits else 0)
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def installed_version(paths: InstallPaths) -> str | None:
    """Version of the installed copy, or None when there is no complete install."""
    try:
        lines = paths.desktop_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    if not paths.binary.is_file():
        return None  # the entry would point nowhere: install again
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() == VERSION_KEY:
            return value.strip() or None
    return None


def needs_install(paths: InstallPaths, version: str = __version__) -> bool:
    installed = installed_version(paths)
    return installed is None or parse_version(installed) < parse_version(version)


def running_binary(compiled: object | None) -> Path | None:
    """The packaged file this process was started from (not the onefile temp folder)."""
    if compiled is None:
        return None
    # A onefile binary unpacks itself and starts us as its child; the parent is the file.
    parent = os.environ.get("NUITKA_ONEFILE_PARENT")
    if parent and parent == str(os.getppid()):
        try:
            return Path(os.readlink(f"/proc/{parent}/exe"))
        except OSError:
            pass
    argv0 = getattr(compiled, "original_argv0", None) or sys.argv[0]
    found = argv0 if os.sep in argv0 else shutil.which(argv0)
    return Path(found).resolve() if found else None


def install(source: Path, icon: Path | None, paths: InstallPaths, version: str = __version__) -> None:
    """Copies the binary and writes the desktop files; replaces an older install."""
    _copy_atomically(source, paths.binary, mode=0o755)
    if icon is not None and icon.is_file():
        _copy_atomically(icon, paths.app_icon, mode=0o644)
        _copy_atomically(icon, paths.mime_icon, mode=0o644)
    _write_atomically(paths.mime_package, _mime_package())
    # The desktop entry goes last: it is what marks the install as complete.
    _write_atomically(paths.desktop_file, desktop_entry(paths, version))
    refresh_desktop_caches(paths)


def uninstall(paths: InstallPaths) -> list[Path]:
    """Removes what install() wrote (never the settings or the user's data)."""
    removed = []
    for path in paths.all_files():
        try:
            path.unlink()
            removed.append(path)
        except FileNotFoundError:
            pass
    refresh_desktop_caches(paths)
    return removed


def desktop_entry(paths: InstallPaths, version: str = __version__) -> str:
    icon = APP_ID if paths.app_icon.is_file() else ""
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "GenericName=Story Editor\n"
        "Comment=Write stories: manuscript, characters, places, events and timelines in one file\n"
        f'Exec="{paths.binary}" %f\n'
        f"Icon={icon}\n"
        "Terminal=false\n"
        "Categories=Office;WordProcessor;\n"
        "Keywords=story;novel;writing;manuscript;book;\n"
        f"MimeType={MIME_TYPE};\n"
        "StartupNotify=true\n"
        f"StartupWMClass={APP_ID}\n"
        f"{VERSION_KEY}={version}\n"
    )


def _mime_package() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
        f'  <mime-type type="{MIME_TYPE}">\n'
        f"    <comment>{APP_NAME} story</comment>\n"
        f'    <icon name="{MIME_ICON}"/>\n'
        f'    <glob pattern="{FILE_PATTERN}" weight="60"/>\n'
        "  </mime-type>\n"
        "</mime-info>\n"
    )


def refresh_desktop_caches(paths: InstallPaths) -> None:
    """Lets the menu, file manager and icon theme notice; missing tools are skipped."""
    data = paths.data_home
    commands = [
        ["update-desktop-database", "-q", str(data / "applications")],
        ["update-mime-database", str(data / "mime")],
        ["gtk-update-icon-cache", "-q", "-t", "-f", str(data / "icons" / "hicolor")],
    ]
    for command in commands:
        if shutil.which(command[0]) is None:
            continue
        try:
            process = subprocess.Popen(
                command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
            )
        except OSError:
            continue
        threading.Thread(target=process.wait, daemon=True).start()  # reaped, no zombie


def _copy_atomically(source: Path, target: Path, mode: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        shutil.copyfile(source, temporary)
        os.chmod(temporary, mode)
        os.replace(temporary, target)  # a running old copy keeps its own file
    finally:
        temporary.unlink(missing_ok=True)


def _write_atomically(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def install_if_newer(compiled: object | None, icon: Path | None) -> str:
    """Called at start-up. Returns what happened, for the debug log."""
    if compiled is None:
        return "skipped: running from source"
    if os.environ.get(SKIP_ENV):
        return f"skipped: {SKIP_ENV} is set"
    source = running_binary(compiled)
    if source is None or not source.is_file():
        return "skipped: cannot find the running binary"
    paths = InstallPaths.for_user()
    if paths.binary.exists() and _same_file(source, paths.binary):
        return "skipped: running the installed copy"
    if not needs_install(paths):
        return f"skipped: version {installed_version(paths)} is installed"
    try:
        install(source, icon, paths)
    except OSError as error:
        return f"failed: {error}"
    return f"installed {__version__} to {paths.binary}"


def _same_file(first: Path, second: Path) -> bool:
    try:
        return first.samefile(second)
    except OSError:
        return False
