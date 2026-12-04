package update

import (
	"context"
	"os"
	"os/exec"

	"beeone_app/agent/hf"
)

// Apply downloads the .exe of the server version, swaps it with the running one and restarts.
func Apply(ctx context.Context, c *hf.Client, version string) error {
	data, err := c.Installer(ctx, "windows")
	if err != nil {
		return err
	}
	self, err := os.Executable()
	if err != nil {
		return err
	}
	old := self + ".old"
	os.Remove(old)
	if err := os.Rename(self, old); err != nil {
		return err
	}
	if err := os.WriteFile(self, data, 0o755); err != nil {
		os.Rename(old, self)
		return err
	}
	cmd := exec.Command(self, os.Args[1:]...)
	if err := cmd.Start(); err != nil {
		return err
	}
	os.Exit(0)
	return nil
}

// Override: Windows replaces the installed file itself.
func Override(string, func(a, b string) bool) string {
	if self, err := os.Executable(); err == nil {
		os.Remove(self + ".old")
	}
	return ""
}

// Exec is not used on Windows.
func Exec(string) error { return nil }
