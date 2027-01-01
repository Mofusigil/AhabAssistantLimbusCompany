#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="$REPO_ROOT/dist/AALC"
APPDIR="$REPO_ROOT/build/AALC.AppDir"
VERSION="${1:-V1.6.2-pr892-linux}"
APPIMAGETOOL="${APPIMAGETOOL:-appimagetool}"
OUT_APPIMAGE="$REPO_ROOT/dist/AALC-${VERSION}-x86_64.AppImage"

if [ ! -x "$DIST_DIR/AALC" ]; then
    echo "Error: $DIST_DIR/AALC not found. Run scripts/build.py first." >&2
    exit 1
fi

rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/aalc"

# PyInstaller onedir binary and _internal runtime must live side-by-side in usr/bin
cp -a "$DIST_DIR/AALC" "$APPDIR/usr/bin/"
if [ -f "$DIST_DIR/AALC-Updater" ]; then
    cp -a "$DIST_DIR/AALC-Updater" "$APPDIR/usr/bin/"
fi
cp -a "$DIST_DIR/_internal" "$APPDIR/usr/bin/"

# Static bundled data (symlinked or seeded into writable ~/.local/share/AALC at runtime)
cp -a "$DIST_DIR/assets" "$APPDIR/usr/share/aalc/"
cp -a "$DIST_DIR/i18n" "$APPDIR/usr/share/aalc/"
cp -a "$DIST_DIR/README.md" "$APPDIR/usr/share/aalc/"
cp -a "$DIST_DIR/LICENSE" "$APPDIR/usr/share/aalc/"

# Desktop entry and icon
cp -a "$REPO_ROOT/assets/logo/my_icon_256.png" "$APPDIR/aalc.png"
ln -sfn "aalc.png" "$APPDIR/.DirIcon"

cat > "$APPDIR/aalc.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=AALC
GenericName=Ahab Assistant for Limbus Company
Comment=Automation helper for Limbus Company (Linux X11 / Wayland)
Exec=AALC %U
Icon=aalc
Categories=Utility;
Terminal=false
StartupWMClass=AALC
EOF

cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

HERE="$(dirname "$(readlink -f "$0")")"
SHARE_DIR="$HERE/usr/share/aalc"
DATA_DIR="${AALC_DATA_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/AALC}"

mkdir -p "$DATA_DIR/assets/config"

# Refresh symlinks to read-only bundled directories/files (mount path changes every run)
for item in i18n README.md LICENSE; do
    if [ -e "$SHARE_DIR/$item" ]; then
        ln -sfn "$SHARE_DIR/$item" "$DATA_DIR/$item"
    fi
done

for entry in "$SHARE_DIR/assets"/*; do
    name="$(basename "$entry")"
    case "$name" in
        config|images)
            ;;
        *)
            ln -sfn "$entry" "$DATA_DIR/assets/$name"
            ;;
    esac
done

# Refresh bundled default config templates & version without touching image_resource_state.json
for cfg_file in "$SHARE_DIR/assets/config"/*; do
    [ -f "$cfg_file" ] || continue
    base="$(basename "$cfg_file")"
    cp -f "$cfg_file" "$DATA_DIR/assets/config/$base"
    chmod u+w "$DATA_DIR/assets/config/$base"
done

# Seed writable assets/images on first run (or on version upgrade if user hasn't synced remote images)
BUNDLED_VER="$(cat "$SHARE_DIR/assets/config/version.txt" 2>/dev/null || echo unknown)"
MARKER="$DATA_DIR/assets/.bundled_images_version"
STATE_FILE="$DATA_DIR/assets/config/image_resource_state.json"

if [ -L "$DATA_DIR/assets/images" ]; then
    rm -f "$DATA_DIR/assets/images"
fi

if [ ! -d "$DATA_DIR/assets/images" ]; then
    cp -a "$SHARE_DIR/assets/images" "$DATA_DIR/assets/images"
    chmod -R u+w "$DATA_DIR/assets/images"
    printf '%s\n' "$BUNDLED_VER" > "$MARKER"
elif [ ! -f "$STATE_FILE" ] && [ "$(cat "$MARKER" 2>/dev/null || true)" != "$BUNDLED_VER" ]; then
    cp -a "$SHARE_DIR/assets/images/." "$DATA_DIR/assets/images/"
    chmod -R u+w "$DATA_DIR/assets/images"
    printf '%s\n' "$BUNDLED_VER" > "$MARKER"
fi

export AALC_DATA_DIR="$DATA_DIR"
cd "$DATA_DIR"
exec "$HERE/usr/bin/AALC" "$@"
EOF

chmod 0755 "$APPDIR/AppRun"

rm -f "$OUT_APPIMAGE"
RUNTIME_ARGS=()
if [ -n "${APPIMAGE_RUNTIME_FILE:-}" ]; then
    RUNTIME_ARGS=(--runtime-file "$APPIMAGE_RUNTIME_FILE")
fi
ARCH=x86_64 "$APPIMAGETOOL" --appimage-extract-and-run --no-appstream "${RUNTIME_ARGS[@]}" "$APPDIR" "$OUT_APPIMAGE"
chmod 0755 "$OUT_APPIMAGE"
echo "AppImage built: $OUT_APPIMAGE"
