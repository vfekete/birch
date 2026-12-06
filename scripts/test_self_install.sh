#!/usr/bin/env bash
# End-to-end check of the packaged binary: self-install, version gate, settings upgrade, uninstall.
# Runs in a throwaway HOME (your own menu and settings are never touched). Usage: scripts/test_self_install.sh dist/birch-X.Y.Z
set -uo pipefail
BIN="$(realpath "${1:?usage: $0 dist/birch-X.Y.Z}")"
V="$("$BIN" --version | awk "{print \$2}")"
H="$(mktemp -d "${TMPDIR:-/tmp}/birch-e2e.XXXX")"
fail=0
check() { if eval "$2"; then echo "  ok   $1"; else echo "  FAIL $1"; fail=1; fi; }
run() {  # runs a binary for a few seconds in the fake HOME, prints its debug lines about install/settings
    env -i HOME="$H" PATH=/usr/bin:/bin QT_QPA_PLATFORM=offscreen BIRCH_DEBUG=1 LANG=C.UTF-8 \
        timeout -s INT 10 "$@" 2>&1 | grep -E "system install|settings upgraded|Traceback|Error" | sed 's/^/    /'
    sleep 0.5
}
D="$H/.local/share"
CONF="$H/.config/birch/birch.conf"

echo "== 1. first start of $BIN, old unversioned config present"
mkdir -p "$(dirname "$CONF")"
printf '[appearance]\nnight_mode=true\n\n[editor]\nfont_family=Serif\nfont_size=11\n' > "$CONF"
run "$BIN"
check "binary installed" "cmp -s '$BIN' '$H/.local/bin/birch'"
check "binary executable" "[ -x '$H/.local/bin/birch' ]"
check "desktop entry" "grep -q '^X-AppVersion=$V' '$D/applications/birch.desktop'"
check "desktop entry valid" "desktop-file-validate '$D/applications/birch.desktop'"
check "app icon" "[ -s '$D/icons/hicolor/256x256/apps/birch.png' ]"
check "mime icon" "[ -s '$D/icons/hicolor/256x256/mimetypes/application-x-birch.png' ]"
check "mime db updated" "grep -q 'application/x-birch' '$D/mime/globs2'"
check "desktop db updated" "grep -q 'application/x-birch=birch.desktop' '$D/applications/mimeinfo.cache'"
check "icon cache" "[ -s '$D/icons/hicolor/icon-theme.cache' ]"
check "settings upgraded" "grep -q '^config_version=1' '$CONF' && grep -q '^app_version=$V' '$CONF'"
check "night_mode → theme=dark" "grep -q '^theme=dark' '$CONF' && ! grep -q night_mode '$CONF'"
check "Serif dropped, size kept" "! grep -q 'font_family=Serif' '$CONF' && grep -q 'font_size=11' '$CONF'"
echo x > "$H/story.birch"  # an empty file is sniffed as application/x-zerosize
check "GIO: Birch opens .birch" "env -i HOME='$H' PATH=/usr/bin:/bin gio mime application/x-birch | grep -q 'Default application.*birch.desktop'"
check "GIO: file type + icon" "env -i HOME='$H' PATH=/usr/bin:/bin gio info -a standard::content-type,standard::icon '$H/story.birch' | grep -q application-x-birch"
check "backup of old config" "grep -q night_mode '$CONF.v0.bak'"

echo "== 2. second start of the same version"
stamp=$(stat -c %Y.%i "$H/.local/bin/birch")
run "$BIN"
check "binary untouched" "[ '$stamp' = \"\$(stat -c %Y.%i '$H/.local/bin/birch')\" ]"
check "no second backup" "[ \$(ls '$H/.config/birch' | grep -c bak) = 1 ]"

echo "== 3. installed copy started from the menu"
run "$H/.local/bin/birch"

echo "== 4. an older version is installed (1.7.0) → upgraded"
printf 'old' > "$H/.local/bin/birch"; chmod +x "$H/.local/bin/birch"
sed -i 's/^X-AppVersion=.*/X-AppVersion=1.7.0/' "$D/applications/birch.desktop"
run "$BIN"
check "binary replaced" "cmp -s '$BIN' '$H/.local/bin/birch'"
check "version $V" "grep -q '^X-AppVersion=$V' '$D/applications/birch.desktop'"

echo "== 5. a newer version is installed (2.0.0) → nothing registered"
printf 'newer' > "$H/.local/bin/birch"; chmod +x "$H/.local/bin/birch"
sed -i 's/^X-AppVersion=.*/X-AppVersion=2.0.0/' "$D/applications/birch.desktop"
before=$(md5sum "$D/applications/birch.desktop")
run "$BIN"
check "binary kept" "[ \"\$(cat '$H/.local/bin/birch')\" = newer ]"
check "entry kept" "[ \"$before\" = \"\$(md5sum '$D/applications/birch.desktop')\" ]"

echo "== 6. settings written by a newer Birch (config_version=7)"
sed -i 's/^config_version=.*/config_version=7/' "$CONF"
run "$BIN"
check "config_version stays 7" "grep -q '^config_version=7' '$CONF'"

echo "== 7. --uninstall"
env -i HOME="$H" PATH=/usr/bin:/bin "$BIN" --uninstall | sed 's/^/    /'
check "files removed" "[ ! -e '$H/.local/bin/birch' ] && [ ! -e '$D/applications/birch.desktop' ] && [ ! -e '$D/mime/packages/birch.xml' ]"
check "settings kept" "[ -f '$CONF' ]"
sleep 1
check "mime type gone from db" "! grep -q 'application/x-birch' '$D/mime/globs2' 2>/dev/null"

echo "== 8. BIRCH_NO_SYSTEM_INSTALL=1"
env -i HOME="$H" PATH=/usr/bin:/bin QT_QPA_PLATFORM=offscreen BIRCH_DEBUG=1 BIRCH_NO_SYSTEM_INSTALL=1 \
    timeout -s INT 10 "$BIN" 2>&1 | grep "system install" | sed 's/^/    /'
check "nothing installed" "[ ! -e '$H/.local/bin/birch' ]"

echo "== leftover processes:"; pgrep -af "main.bin|$BIN" | grep -v test_self_install || echo "  none"
rm -rf "$H"
[ $fail = 0 ] && echo "ALL OK" || echo "SOME CHECKS FAILED"
