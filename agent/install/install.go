// Package install registers the program for autostart without questions.
//
// Source: docs/роздріб/програма-каси.md «Встановлення»: the installer copies the program, registers the
// autostart (Windows — the autostart of the user; Linux — systemd --user or the session autostart), on
// Windows installs the USB-RNDIS driver (the only possible action of the user is to confirm it) and
// starts the program.
package install

import (
	"io"
	"os"
	"path/filepath"
)

// copyFile copies src to dst with mode 0755.
func copyFile(src, dst string) error {
	if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
		return err
	}
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	tmp := dst + ".new"
	out, err := os.OpenFile(tmp, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0o755)
	if err != nil {
		return err
	}
	if _, err := io.Copy(out, in); err != nil {
		out.Close()
		return err
	}
	if err := out.Close(); err != nil {
		return err
	}
	return os.Rename(tmp, dst)
}
