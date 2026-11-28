package discovery

import (
	"errors"
	"os/exec"
	"strings"
	"syscall"
)

// TaskName is the scheduled task created by the installer (elevated) that adds the address to the
// RNDIS adapter: the program itself runs as the user and cannot change adapters.
const TaskName = "HiveFirm Kasa RNDIS"

// EnsureRNDIS starts the helper task of the installer when an RNDIS adapter is present.
func EnsureRNDIS() (string, error) {
	cmd := exec.Command("powershell", "-NoProfile", "-Command",
		"(Get-NetAdapter | Where-Object { $_.InterfaceDescription -match 'RNDIS' } | Select-Object -First 1).Name")
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	out, err := cmd.Output()
	name := strings.TrimSpace(string(out))
	if err != nil || name == "" {
		return "", nil
	}
	run := exec.Command("schtasks", "/Run", "/TN", TaskName)
	run.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if out, err := run.CombinedOutput(); err != nil {
		return "", errors.New(strings.TrimSpace(string(out)))
	}
	return name + " " + HostAddress, nil
}

// AddAddress is run by the elevated helper task: netsh adds HostAddress to the RNDIS adapter.
func AddAddress() error {
	cmd := exec.Command("powershell", "-NoProfile", "-Command",
		"$a = Get-NetAdapter | Where-Object { $_.InterfaceDescription -match 'RNDIS' } | Select-Object -First 1; "+
			"if ($a -and -not (Get-NetIPAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -like '192.168.8.*' })) "+
			"{ New-NetIPAddress -InterfaceIndex $a.ifIndex -IPAddress 192.168.8.1 -PrefixLength 24 | Out-Null }")
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	out, err := cmd.CombinedOutput()
	if err != nil {
		return errors.New(strings.TrimSpace(string(out)))
	}
	return nil
}
