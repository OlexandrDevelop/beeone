package install

import (
	"embed"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"

	"hivefirm/agent/discovery"
	"hivefirm/agent/update"
)

//go:embed driver
var driver embed.FS

// RunKey is the autostart of the user.
const RunKey = `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`

// Target is the installed program.
func Target() string { return filepath.Join(update.Home(), "hivefirm-kasa.exe") }

// Needed: the .exe started from elsewhere (the downloaded installer) installs itself.
func Needed() bool {
	self, err := os.Executable()
	return err == nil && !strings.EqualFold(filepath.Clean(self), filepath.Clean(Target()))
}

func hidden(name string, args ...string) *exec.Cmd {
	cmd := exec.Command(name, args...)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	return cmd
}

// Run copies the program, registers the autostart, runs the elevated part (driver, RNDIS helper)
// and starts the installed program.
func Run() error {
	self, err := os.Executable()
	if err != nil {
		return err
	}
	target := Target()
	hidden("taskkill", "/IM", "hivefirm-kasa.exe", "/F").Run()
	if err := copyFile(self, target); err != nil {
		return err
	}
	if err := hidden("reg", "add", RunKey, "/v", "HiveFirm Kasa", "/t", "REG_SZ", "/d", `"`+target+`"`, "/f").Run(); err != nil {
		return err
	}
	// The only possible question: Windows asks to confirm the elevation for the driver.
	hidden("powershell", "-NoProfile", "-Command",
		"Start-Process -FilePath '"+target+"' -ArgumentList 'install-system' -Verb RunAs -Wait -WindowStyle Hidden").Run()
	return exec.Command(target).Start()
}

// System (elevated): installs the embedded driver files and the task that adds the address of the
// RNDIS network to the adapter whenever a network is connected.
func System() error {
	dir, err := os.MkdirTemp("", "hivefirm-kasa-driver")
	if err != nil {
		return err
	}
	defer os.RemoveAll(dir)
	entries, _ := driver.ReadDir("driver")
	infs := 0
	for _, e := range entries {
		data, err := driver.ReadFile("driver/" + e.Name())
		if err != nil {
			continue
		}
		os.WriteFile(filepath.Join(dir, e.Name()), data, 0o644)
		if strings.EqualFold(filepath.Ext(e.Name()), ".inf") {
			infs++
		}
	}
	if infs > 0 {
		hidden("pnputil", "/add-driver", filepath.Join(dir, "*.inf"), "/install").Run()
	}
	target := Target()
	hidden("schtasks", "/Create", "/F", "/TN", discovery.TaskName, "/RU", "SYSTEM", "/RL", "HIGHEST", "/SC", "ONEVENT",
		"/EC", "Microsoft-Windows-NetworkProfile/Operational", "/MO", "*[System[EventID=10000]]",
		"/TR", `"`+target+`" rndis-address`).Run()
	return discovery.AddAddress()
}
