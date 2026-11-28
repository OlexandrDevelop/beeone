// Package update replaces the program with the installer of the server version.
//
// Source: docs/роздріб/програма-каси.md «Встановлення»: when the program is older than the server, it
// downloads the new installer from the same server and restarts between receipts.
package update

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

// BinaryName of the program inside the .deb.
const BinaryName = "hivefirm-kasa"

// Home is the directory of the program in the profile of the user.
func Home() string {
	if local := os.Getenv("LOCALAPPDATA"); local != "" {
		return filepath.Join(local, "HiveFirm", "Kasa")
	}
	home, _ := os.UserHomeDir()
	return filepath.Join(home, ".local", "share", "HiveFirm", "Kasa")
}

// UserBinary is the updated binary of a .deb installation (the user cannot replace /usr/bin).
func UserBinary() string { return filepath.Join(Home(), "bin", BinaryName) }

// ExtractDeb returns the program binary of a .deb (ar archive with data.tar.gz).
func ExtractDeb(deb []byte) ([]byte, error) {
	if !bytes.HasPrefix(deb, []byte("!<arch>\n")) {
		return nil, errors.New("not a deb archive")
	}
	rest := deb[8:]
	for len(rest) >= 60 {
		header := rest[:60]
		name := strings.TrimRight(strings.TrimSpace(string(header[:16])), "/")
		size, err := strconv.Atoi(strings.TrimSpace(string(header[48:58])))
		if err != nil || size < 0 || 60+size > len(rest) {
			return nil, errors.New("broken deb archive")
		}
		body := rest[60 : 60+size]
		rest = rest[60+size:]
		if size%2 == 1 && len(rest) > 0 {
			rest = rest[1:]
		}
		if name != "data.tar.gz" {
			continue
		}
		gz, err := gzip.NewReader(bytes.NewReader(body))
		if err != nil {
			return nil, err
		}
		tr := tar.NewReader(gz)
		for {
			h, err := tr.Next()
			if err != nil {
				return nil, errors.New("no program in the deb archive")
			}
			if strings.TrimPrefix(h.Name, "./") == "usr/bin/"+BinaryName {
				return io.ReadAll(tr)
			}
		}
	}
	return nil, errors.New("no data.tar.gz in the deb archive")
}

// replace writes data to path through a temporary file and an atomic rename.
func replace(path string, data []byte) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	tmp := path + ".new"
	if err := os.WriteFile(tmp, data, 0o755); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}
