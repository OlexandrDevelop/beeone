package install

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"

	"hivefirm/agent/update"
)

// Unit is the systemd --user unit of the program.
const Unit = "hivefirm-kasa.service"

// Target is where the program of the user lives (the AppImage or the binary).
func Target() string {
	if os.Getenv("APPIMAGE") != "" {
		return filepath.Join(update.Home(), "HiveFirm-Kasa.AppImage")
	}
	return filepath.Join(update.Home(), "bin", update.BinaryName)
}

// Needed: an AppImage started from elsewhere installs itself; the .deb installs with dpkg.
func Needed() bool {
	app := os.Getenv("APPIMAGE")
	return app != "" && app != Target()
}

// Run copies the program to the profile of the user and registers systemd --user (or the session
// autostart when there is no systemd), then starts it.
func Run() error {
	src := os.Getenv("APPIMAGE")
	if src == "" {
		src, _ = os.Executable()
	}
	target := Target()
	if src != target {
		if err := copyFile(src, target); err != nil {
			return err
		}
	}
	config, _ := os.UserConfigDir()
	unit := fmt.Sprintf("[Unit]\nDescription=HiveFirm Kasa (програма каси)\nAfter=network-online.target\n\n[Service]\nExecStart=%q\nRestart=always\nRestartSec=3\n\n[Install]\nWantedBy=default.target\n", target)
	unitPath := filepath.Join(config, "systemd", "user", Unit)
	if err := os.MkdirAll(filepath.Dir(unitPath), 0o755); err != nil {
		return err
	}
	if err := os.WriteFile(unitPath, []byte(unit), 0o644); err != nil {
		return err
	}
	if exec.Command("systemctl", "--user", "daemon-reload").Run() == nil &&
		exec.Command("systemctl", "--user", "enable", "--now", Unit).Run() == nil {
		return nil
	}
	os.Remove(unitPath)
	desktop := fmt.Sprintf("[Desktop Entry]\nType=Application\nName=HiveFirm Kasa\nExec=%q\nX-GNOME-Autostart-enabled=true\nNoDisplay=true\n", target)
	auto := filepath.Join(config, "autostart", "hivefirm-kasa.desktop")
	if err := os.MkdirAll(filepath.Dir(auto), 0o755); err != nil {
		return err
	}
	if err := os.WriteFile(auto, []byte(desktop), 0o644); err != nil {
		return err
	}
	cmd := exec.Command(target)
	cmd.Env = withoutAppImage(os.Environ())
	return cmd.Start()
}

func withoutAppImage(env []string) []string {
	var out []string
	for _, e := range env {
		if len(e) < 9 || e[:9] != "APPIMAGE=" {
			out = append(out, e)
		}
	}
	return out
}

// System is the elevated part of the Windows installer.
func System() error { return nil }
