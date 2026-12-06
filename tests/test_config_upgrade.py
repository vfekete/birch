from PySide6.QtCore import QSettings

from birch import config_upgrade
from birch.config_upgrade import (
    CONFIG_VERSION,
    KEY_APP_VERSION,
    KEY_CONFIG_VERSION,
    stored_config_version,
    upgrade_settings,
)


def store_at(path):
    return QSettings(str(path), QSettings.Format.IniFormat)


def test_new_file_is_stamped_without_migrating(tmp_path):
    store = store_at(tmp_path / "birch.conf")
    result = upgrade_settings(store, "1.8.0")
    assert not result.upgraded and result.backup is None
    assert int(store.value(KEY_CONFIG_VERSION)) == CONFIG_VERSION
    assert store.value(KEY_APP_VERSION) == "1.8.0"
    assert not list(tmp_path.glob("*.bak"))


def test_unversioned_file_is_upgraded_with_backup(tmp_path):
    path = tmp_path / "birch.conf"
    path.write_text(
        "[appearance]\nnight_mode=true\n\n[editor]\nfont_family=Serif\nfont_size=11\n", encoding="utf-8"
    )
    store = store_at(path)
    assert stored_config_version(store) == 0

    result = upgrade_settings(store, "1.8.0")
    assert result.upgraded and (result.from_version, result.to_version) == (0, CONFIG_VERSION)
    assert result.backup == tmp_path / "birch.conf.v0.bak"
    assert "night_mode=true" in result.backup.read_text()

    reread = store_at(path)
    assert reread.value("appearance/theme") == "dark"
    assert reread.value("appearance/night_mode") is None
    assert reread.value("editor/font_family") is None  # back to the book font default
    assert int(reread.value("editor/font_size")) == 11  # the user's own choice stays
    assert int(reread.value(KEY_CONFIG_VERSION)) == CONFIG_VERSION


def test_night_mode_does_not_override_a_chosen_theme(tmp_path):
    path = tmp_path / "birch.conf"
    path.write_text("[appearance]\nnight_mode=false\ntheme=system\n", encoding="utf-8")
    store = store_at(path)
    upgrade_settings(store, "1.8.0")
    assert store.value("appearance/theme") == "system"
    assert store.value("appearance/night_mode") is None


def test_steps_run_once_and_in_order(tmp_path, monkeypatch):
    calls = []
    steps = [lambda store, n=n: calls.append(n) for n in (1, 2, 3)]
    monkeypatch.setattr(config_upgrade, "MIGRATIONS", steps)
    monkeypatch.setattr(config_upgrade, "CONFIG_VERSION", 3)
    store = store_at(tmp_path / "birch.conf")
    store.setValue(KEY_CONFIG_VERSION, 1)
    store.setValue("editor/font_size", 12)

    result = upgrade_settings(store, "2.0.0")
    assert calls == [2, 3]
    assert result.backup == tmp_path / "birch.conf.v1.bak"
    upgrade_settings(store, "2.0.0")
    assert calls == [2, 3]


def test_file_from_a_newer_version_is_left_alone(tmp_path):
    path = tmp_path / "birch.conf"
    path.write_text(
        f"[meta]\nconfig_version={CONFIG_VERSION + 5}\napp_version=9.0.0\n\n[appearance]\nnight_mode=true\n",
        encoding="utf-8",
    )
    before = path.read_text()
    result = upgrade_settings(store_at(path), "1.8.0")
    assert not result.upgraded
    assert path.read_text() == before
