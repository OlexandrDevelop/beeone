//go:build !windows

package update

import (
	"context"
	"os"
	"syscall"

	"beeone_app/agent/hf"
)

// Apply downloads the installer of the server version and execs the new program in place.
func Apply(ctx context.Context, c *hf.Client, version string) error {
	target := os.Getenv("APPIMAGE")
	var data []byte
	var err error
	if target != "" {
		data, err = c.Installer(ctx, "linux-appimage")
	} else {
		var deb []byte
		if deb, err = c.Installer(ctx, "linux"); err == nil {
			data, err = ExtractDeb(deb)
		}
		target = UserBinary()
	}
	if err != nil {
		return err
	}
	if err := replace(target, data); err != nil {
		return err
	}
	if target == UserBinary() {
		os.WriteFile(target+".version", []byte(version), 0o644)
	}
	return syscall.Exec(target, os.Args, os.Environ())
}

// Override returns the updated user binary of a .deb installation when it is newer.
func Override(current string, newer func(a, b string) bool) string {
	self, _ := os.Executable()
	if os.Getenv("APPIMAGE") != "" || self == UserBinary() {
		return ""
	}
	v, err := os.ReadFile(UserBinary() + ".version")
	if err != nil || !newer(string(v), current) {
		return ""
	}
	return UserBinary()
}

// Exec replaces the process with the binary.
func Exec(path string) error { return syscall.Exec(path, os.Args, os.Environ()) }
