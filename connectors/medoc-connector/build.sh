#!/bin/sh
# Builds BeeOne Конектор for Windows (no cgo):
#   dist/beeone-medoc.exe     — 64-bit
#   dist/beeone-medoc-32.exe  — 32-bit (for 32-bit M.E.Doc)
set -eu
cd "$(dirname "$0")"
# the product version (app/beeone_app/__init__.py): one for the site, the image and the programs on the PC
VERSION="${VERSION:-$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' ../../app/beeone_app/__init__.py)}"
LDFLAGS="-s -w -H windowsgui -X main.version=${VERSION}"
mkdir -p dist
GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -ldflags "$LDFLAGS" -o dist/beeone-medoc.exe .
GOOS=windows GOARCH=386   CGO_ENABLED=0 go build -trimpath -ldflags "$LDFLAGS" -o dist/beeone-medoc-32.exe .
ls -l dist/
