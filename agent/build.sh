#!/usr/bin/env bash
# Builds HiveFirm Kasa (ROZ-308) for the target OS of the specification — Windows and Linux (amd64) —
# and publishes the installers of the server version in app/beeone_app/public/agent/:
#   HiveFirm-Kasa-<version>.exe       Windows: one static executable that installs itself
#   HiveFirm-Kasa-<version>.deb       Linux: dpkg, systemd --user for every user
#   HiveFirm-Kasa-<version>.AppImage  Linux: installs itself into the profile, systemd --user
# and the binaries of the tests in agent/dist/ (the MG emulator is committed: the test container has no Go).
#
# Needs: go, mksquashfs (squashfs-tools) and the AppImage type-2 runtime (downloaded once, checked by SHA-256).
# Environment: VERSION (default: app/beeone_app/__init__.py — the product version), OUT_DIR, DIST_DIR, APPIMAGE_RUNTIME (a local runtime file).
set -euo pipefail

AGENT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$AGENT")"
VERSION="${VERSION:-$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$ROOT/app/beeone_app/__init__.py")}"
OUT_DIR="${OUT_DIR:-$ROOT/app/beeone_app/public/agent}"
DIST_DIR="${DIST_DIR:-$AGENT/dist}"
RUNTIME_URL="https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64"
RUNTIME_SHA256="2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"

[ -n "$VERSION" ] || { echo "build.sh: no version" >&2; exit 1; }
command -v go >/dev/null || { echo "build.sh: go is required" >&2; exit 1; }
command -v mksquashfs >/dev/null || { echo "build.sh: mksquashfs (squashfs-tools) is required" >&2; exit 1; }

runtime_file() {
	local file="${APPIMAGE_RUNTIME:-${XDG_CACHE_HOME:-$HOME/.cache}/beeone-agent/runtime-x86_64-20251108}"
	if [ ! -f "$file" ]; then
		mkdir -p "$(dirname "$file")"
		curl -fsSL -o "$file.part" "$RUNTIME_URL"
		mv "$file.part" "$file"
	fi
	echo "$RUNTIME_SHA256  $file" | sha256sum -c --status || { echo "build.sh: SHA-256 of $file does not match" >&2; exit 1; }
	echo "$file"
}

cd "$AGENT"
export CGO_ENABLED=0 GOFLAGS="-trimpath" GOAMD64=v1
LDFLAGS="-s -w -buildid= -X main.version=$VERSION"
mkdir -p "$OUT_DIR" "$DIST_DIR/linux-amd64" "$DIST_DIR/windows-amd64"

echo ">> go vet"
go vet ./...
GOOS=windows GOARCH=amd64 go vet ./...

echo ">> build $VERSION"
GOOS=windows GOARCH=amd64 go build -ldflags "$LDFLAGS -H=windowsgui" -o "$DIST_DIR/windows-amd64/beeone-kasa.exe" .
GOOS=linux GOARCH=amd64 go build -ldflags "$LDFLAGS" -o "$DIST_DIR/linux-amd64/beeone-kasa" .
GOOS=linux GOARCH=amd64 go build -ldflags "-s -w -buildid=" -o "$DIST_DIR/linux-amd64/mg-emulator" ./cmd/mg-emulator

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
go build -o "$TMP/pack" ./tools/pack

echo ">> packages"
rm -f "$OUT_DIR"/HiveFirm-Kasa-*.exe "$OUT_DIR"/HiveFirm-Kasa-*.deb "$OUT_DIR"/HiveFirm-Kasa-*.AppImage
cp "$DIST_DIR/windows-amd64/beeone-kasa.exe" "$OUT_DIR/HiveFirm-Kasa-$VERSION.exe"
"$TMP/pack" deb -bin "$DIST_DIR/linux-amd64/beeone-kasa" -version "$VERSION" -files packaging/linux -out "$OUT_DIR/HiveFirm-Kasa-$VERSION.deb"
"$TMP/pack" appdir -bin "$DIST_DIR/linux-amd64/beeone-kasa" -files packaging/linux -out "$TMP/AppDir"
mksquashfs "$TMP/AppDir" "$TMP/app.squashfs" -comp zstd -root-owned -noappend -no-xattrs -mkfs-time 0 -all-time 0 -quiet >/dev/null
cat "$(runtime_file)" "$TMP/app.squashfs" > "$OUT_DIR/HiveFirm-Kasa-$VERSION.AppImage"
chmod 755 "$OUT_DIR/HiveFirm-Kasa-$VERSION.AppImage"

ls -l "$OUT_DIR"/HiveFirm-Kasa-"$VERSION".* "$DIST_DIR"/*/*
