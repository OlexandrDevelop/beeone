package discovery

import (
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

// rndisAdapters are the interfaces bound to the rndis_host driver (USB-RNDIS of the device).
func rndisAdapters() []string {
	var out []string
	links, _ := filepath.Glob("/sys/class/net/*/device/driver")
	for _, link := range links {
		target, err := os.Readlink(link)
		if err == nil && strings.HasSuffix(target, "/rndis_host") {
			out = append(out, filepath.Base(filepath.Dir(filepath.Dir(link))))
		}
	}
	return out
}

// EnsureRNDIS adds HostAddress to the RNDIS adapter through NetworkManager (nmcli works for the
// user of the active session without root).
func EnsureRNDIS() (string, error) {
	adapters := rndisAdapters()
	if len(adapters) == 0 {
		return "", nil
	}
	if _, err := exec.LookPath("nmcli"); err != nil {
		return "", errors.New("nmcli not found")
	}
	name := adapters[0]
	conn := "HiveFirm MG " + name
	if exec.Command("nmcli", "-t", "connection", "show", conn).Run() != nil {
		args := []string{"connection", "add", "type", "ethernet", "ifname", name, "con-name", conn,
			"ipv4.method", "manual", "ipv4.addresses", HostAddress, "ipv4.never-default", "yes", "ipv6.method", "ignore"}
		if out, err := exec.Command("nmcli", args...).CombinedOutput(); err != nil {
			return "", errors.New(strings.TrimSpace(string(out)))
		}
	}
	if out, err := exec.Command("nmcli", "connection", "up", conn).CombinedOutput(); err != nil {
		return "", errors.New(strings.TrimSpace(string(out)))
	}
	return name + " " + HostAddress, nil
}
