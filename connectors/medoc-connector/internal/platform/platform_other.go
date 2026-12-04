//go:build !windows

// Package platform: non-Windows stubs so the connector can be built and run
// on Linux for HTTP-level debugging (M.E.Doc is reported as not installed,
// unknown origins are denied — add them to config.json by hand).
package platform

import (
	"fmt"
	"os"
	"os/signal"
	"path/filepath"

	"beeone_app/medoc-connector/internal/medoc"
)

// DataDir is <user cache>/HiveFirm/Medoc.
func DataDir() (string, error) {
	base, err := os.UserCacheDir()
	if err != nil {
		return "", err
	}
	return filepath.Join(base, "HiveFirm", "Medoc"), nil
}

// AttachConsole is a no-op outside Windows.
func AttachConsole() {}

// Ask denies (no GUI).
func Ask(origin string) bool {
	fmt.Fprintf(os.Stderr, "origin %s is not in allowed_origins of config.json — denied\n", origin)
	return false
}

func Info(text string)     { fmt.Fprintln(os.Stderr, text) }
func ErrorBox(text string) { fmt.Fprintln(os.Stderr, "ERROR:", text) }

func InstalledPath(dataDir string) string  { return filepath.Join(dataDir, "beeone-medoc") }
func RunningInstalled(dataDir string) bool { return true }
func Install(dataDir string) (string, error) {
	return "", fmt.Errorf("встановлення лише у Windows")
}
func SetAutorun(path string) error { return nil }
func Uninstall() error             { return nil }
func StartDetached(path string, args ...string) error {
	return fmt.Errorf("лише у Windows")
}

// LaunchMedoc is unsupported.
func LaunchMedoc(configured string) error {
	return medoc.Errf(medoc.CodeNotFound, "M.E.Doc працює лише у Windows")
}

// RunUI blocks until Ctrl+C.
func RunUI(version, dataDir, logPath string, onQuit func()) {
	ch := make(chan os.Signal, 1)
	signal.Notify(ch, os.Interrupt)
	<-ch
	onQuit()
}
