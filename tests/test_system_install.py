import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from birch import system_install
from birch.system_install import (
    InstallPaths,
    install,
    install_if_newer,
    installed_version,
    needs_install,
    parse_version,
    uninstall,
)


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv(system_install.SKIP_ENV, raising=False)
    monkeypatch.setattr(system_install, "refresh_desktop_caches", lambda paths: None)
    return home


def make_binary(folder: Path, name: str, content: bytes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    binary = folder / name
    binary.write_bytes(content)
    binary.chmod(0o755)
    return binary


def make_icon(tmp_path: Path) -> Path:
    icon = tmp_path / "icon.png"
    icon.write_bytes(b"png")
    return icon


def compiled_from(binary: Path):
    return SimpleNamespace(original_argv0=str(binary))


def test_paths_follow_home_and_xdg_data_home(tmp_path):
    paths = InstallPaths.for_user({"HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path / "data")})
    assert paths.binary == tmp_path / ".local/bin/birch"
    assert paths.desktop_file == tmp_path / "data/applications/birch.desktop"
    assert paths.app_icon == tmp_path / "data/icons/hicolor/256x256/apps/birch.png"
    assert paths.mime_package == tmp_path / "data/mime/packages/birch.xml"


@pytest.mark.parametrize(
    ("older", "newer"),
    [("1.7.1", "1.8.0"), ("1.9.0", "1.10.0"), ("1.8", "1.8.1"), ("0.9.9", "1.0.0"), ("1.8.0rc1", "1.8.1")],
)
def test_versions_compare_as_numbers(older, newer):
    assert parse_version(older) < parse_version(newer)


def test_trailing_zeros_dont_matter():
    assert parse_version("1.8") == parse_version("1.8.0")


def test_install_writes_everything(home, tmp_path):
    paths = InstallPaths.for_user()
    source = make_binary(tmp_path / "dist", "birch-1.8.0", b"new")
    install(source, make_icon(tmp_path), paths, "1.8.0")

    assert paths.binary.read_bytes() == b"new"
    assert os.access(paths.binary, os.X_OK)
    assert paths.app_icon.is_file() and paths.mime_icon.is_file()
    entry = paths.desktop_file.read_text()
    assert f'Exec="{paths.binary}" %f' in entry
    assert "Icon=birch\n" in entry
    assert "MimeType=application/x-birch;" in entry
    assert "*.birch" in paths.mime_package.read_text()
    assert installed_version(paths) == "1.8.0"
    assert not list(paths.binary.parent.glob(".*.tmp"))


def test_equal_or_newer_install_is_kept(home, tmp_path):
    paths = InstallPaths.for_user()
    install(make_binary(tmp_path / "a", "birch", b"1.8.0"), None, paths, "1.8.0")
    assert not needs_install(paths, "1.8.0")
    assert not needs_install(paths, "1.7.1")
    assert needs_install(paths, "1.8.1")


def test_missing_binary_or_entry_means_not_installed(home, tmp_path):
    paths = InstallPaths.for_user()
    install(make_binary(tmp_path / "a", "birch", b"x"), None, paths, "1.8.0")
    paths.binary.unlink()
    assert installed_version(paths) is None
    assert needs_install(paths, "1.0.0")


def test_install_if_newer_upgrades_then_skips(home, tmp_path):
    icon = make_icon(tmp_path)
    paths = InstallPaths.for_user()
    old = make_binary(tmp_path / "dist", "birch-1.7.9", b"old")
    install(old, icon, paths, "1.7.9")

    new = make_binary(tmp_path / "dist", "birch-1.8.0", b"new")
    assert install_if_newer(compiled_from(new), icon).startswith("installed")
    assert paths.binary.read_bytes() == b"new"
    assert installed_version(paths) == system_install.__version__

    assert install_if_newer(compiled_from(new), icon).startswith("skipped: version")


def test_older_binary_registers_nothing(home, tmp_path, monkeypatch):
    paths = InstallPaths.for_user()
    install(make_binary(tmp_path / "a", "birch", b"newest"), None, paths, "99.0.0")
    before = paths.desktop_file.read_text()

    old = make_binary(tmp_path / "dist", "birch-1.8.0", b"older")
    assert install_if_newer(compiled_from(old), None) == "skipped: version 99.0.0 is installed"
    assert paths.binary.read_bytes() == b"newest"
    assert paths.desktop_file.read_text() == before


def test_installed_copy_does_not_reinstall_itself(home, tmp_path):
    paths = InstallPaths.for_user()
    make_binary(paths.binary.parent, "birch", b"self")
    assert install_if_newer(compiled_from(paths.binary), None) == "skipped: running the installed copy"
    assert not paths.desktop_file.exists()


def test_source_runs_and_opt_out_install_nothing(home, tmp_path, monkeypatch):
    binary = make_binary(tmp_path / "dist", "birch-1.8.0", b"x")
    assert install_if_newer(None, None) == "skipped: running from source"
    monkeypatch.setenv(system_install.SKIP_ENV, "1")
    assert install_if_newer(compiled_from(binary), None).startswith("skipped: BIRCH_NO_SYSTEM_INSTALL")
    assert not InstallPaths.for_user().desktop_file.exists()


def test_uninstall_removes_only_installed_files(home, tmp_path):
    paths = InstallPaths.for_user()
    install(make_binary(tmp_path / "a", "birch", b"x"), make_icon(tmp_path), paths, "1.8.0")
    neighbour = paths.desktop_file.parent / "other.desktop"
    neighbour.write_text("[Desktop Entry]\n")

    removed = uninstall(paths)
    assert set(removed) == set(paths.all_files())
    assert neighbour.exists()
    assert uninstall(paths) == []
