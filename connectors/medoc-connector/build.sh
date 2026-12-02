#!/bin/sh
# Builds HiveFirm Конектор for Windows (no cgo):
#   dist/hivefirm-medoc.exe     — 64-bit
#   dist/hivefirm-medoc-32.exe  — 32-bit (for 32-bit M.E.Doc)
set -eu
cd "$(dirname "$0")"
VERSION="${VERSION:-1.1.0}"
LDFLAGS="-s -w -H windowsgui -X main.version=${VERSION}"
mkdir -p dist
GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -ldflags "$LDFLAGS" -o dist/hivefirm-medoc.exe .
GOOS=windows GOARCH=386   CGO_ENABLED=0 go build -trimpath -ldflags "$LDFLAGS" -o dist/hivefirm-medoc-32.exe .
ls -l dist/
