//go:build windows

// Package platform holds the Windows-only parts: message boxes, install into
// %LOCALAPPDATA%, autorun, locating ezvit.exe and the tray icon.
package platform

import (
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"

	"fyne.io/systray"
	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"

	"hivefirm/medoc-connector/internal/medoc"
)

const (
	runKeyPath = `Software\Microsoft\Windows\CurrentVersion\Run`
	runValue   = "HiveFirmMedoc"
	exeName    = "hivefirm-medoc.exe"
	title      = "HiveFirm Конектор"

	mbOK            = 0x00000000
	mbYesNo         = 0x00000004
	mbIconError     = 0x00000010
	mbIconQuestion  = 0x00000020
	mbIconInfo      = 0x00000040
	mbSetForeground = 0x00010000
	mbTopmost       = 0x00040000
	idYes           = 6
)

// AttachConsole makes -console output visible: a -H windowsgui program has no
// console, so attach to the parent's (cmd/PowerShell) and reopen stdout/stderr.
func AttachConsole() {
	const attachParent = ^uintptr(0) // ATTACH_PARENT_PROCESS
	r, _, _ := windows.NewLazySystemDLL("kernel32.dll").NewProc("AttachConsole").Call(attachParent)
	if r == 0 {
		return
	}
	if f, err := os.OpenFile("CONOUT$", os.O_WRONLY, 0); err == nil {
		os.Stdout, os.Stderr = f, f
	}
}

// DataDir is %LOCALAPPDATA%\HiveFirm\Medoc.
func DataDir() (string, error) {
	base := os.Getenv("LOCALAPPDATA")
	if base == "" {
		var err error
		if base, err = os.UserCacheDir(); err != nil {
			return "", err
		}
	}
	return filepath.Join(base, "HiveFirm", "Medoc"), nil
}

func msgBox(text string, flags uint32) int32 {
	t, _ := windows.UTF16PtrFromString(text)
	c, _ := windows.UTF16PtrFromString(title)
	r, _ := windows.MessageBox(0, t, c, flags|mbTopmost|mbSetForeground)
	return r
}

// Ask shows the origin permission dialog.
func Ask(origin string) bool {
	return msgBox("Дозволити сайту "+origin+" передавати документи в M.E.Doc?", mbYesNo|mbIconQuestion) == idYes
}

// Info shows an information box.
func Info(text string) { msgBox(text, mbOK|mbIconInfo) }

// ErrorBox shows an error box.
func ErrorBox(text string) { msgBox(text, mbOK|mbIconError) }

func exePath() (string, error) {
	p, err := os.Executable()
	if err != nil {
		return "", err
	}
	if r, err := filepath.EvalSymlinks(p); err == nil {
		p = r
	}
	return filepath.Clean(p), nil
}

// InstalledPath is the exe inside dataDir.
func InstalledPath(dataDir string) string { return filepath.Join(dataDir, exeName) }

// RunningInstalled reports whether this exe already is dataDir\hivefirm-medoc.exe.
func RunningInstalled(dataDir string) bool {
	p, err := exePath()
	if err != nil {
		return true
	}
	return strings.EqualFold(p, filepath.Clean(InstalledPath(dataDir)))
}

// Install copies this exe into dataDir (a running old copy is renamed away,
// which Windows allows) and sets the autorun value. Returns the installed path.
func Install(dataDir string) (string, error) {
	src, err := exePath()
	if err != nil {
		return "", err
	}
	if err := os.MkdirAll(dataDir, 0o755); err != nil {
		return "", err
	}
	dst := InstalledPath(dataDir)
	tmp := dst + ".new"
	if err := copyFile(src, tmp); err != nil {
		return "", err
	}
	if _, err := os.Stat(dst); err == nil {
		if err := os.Remove(dst); err != nil {
			old := dst + ".old"
			_ = os.Remove(old)
			if err := os.Rename(dst, old); err != nil {
				_ = os.Remove(tmp)
				return "", fmt.Errorf("не вдалося замінити %s: %w", dst, err)
			}
		}
	}
	if err := os.Rename(tmp, dst); err != nil {
		return "", err
	}
	if err := SetAutorun(dst); err != nil {
		return dst, err
	}
	return dst, nil
}

func copyFile(src, dst string) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	out, err := os.Create(dst)
	if err != nil {
		return err
	}
	if _, err := io.Copy(out, in); err != nil {
		out.Close()
		return err
	}
	return out.Close()
}

// SetAutorun writes HKCU\...\Run\HiveFirmMedoc.
func SetAutorun(path string) error {
	k, _, err := registry.CreateKey(registry.CURRENT_USER, runKeyPath, registry.SET_VALUE)
	if err != nil {
		return err
	}
	defer k.Close()
	return k.SetStringValue(runValue, `"`+path+`"`)
}

// Uninstall removes the autorun value.
func Uninstall() error {
	k, err := registry.OpenKey(registry.CURRENT_USER, runKeyPath, registry.SET_VALUE)
	if err != nil {
		return err
	}
	defer k.Close()
	if err := k.DeleteValue(runValue); err != nil && !errors.Is(err, registry.ErrNotExist) {
		return err
	}
	return nil
}

// StartDetached starts path without waiting for it.
func StartDetached(path string, args ...string) error {
	cmd := exec.Command(path, args...)
	cmd.Dir = filepath.Dir(path)
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: windows.DETACHED_PROCESS | windows.CREATE_NEW_PROCESS_GROUP}
	if err := cmd.Start(); err != nil {
		return err
	}
	return cmd.Process.Release()
}

// medocDirs lists candidate M.E.Doc installation folders.
func medocDirs(configured string) []string {
	var dirs []string
	if strings.TrimSpace(configured) != "" {
		dirs = append(dirs, configured)
	}
	const unin = `SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall`
	for _, view := range []uint32{registry.WOW64_64KEY, registry.WOW64_32KEY} {
		k, err := registry.OpenKey(registry.LOCAL_MACHINE, unin, registry.ENUMERATE_SUB_KEYS|registry.READ|view)
		if err != nil {
			continue
		}
		names, _ := k.ReadSubKeyNames(-1)
		k.Close()
		for _, n := range names {
			sk, err := registry.OpenKey(registry.LOCAL_MACHINE, unin+`\`+n, registry.QUERY_VALUE|view)
			if err != nil {
				continue
			}
			dn, _, _ := sk.GetStringValue("DisplayName")
			loc, _, _ := sk.GetStringValue("InstallLocation")
			sk.Close()
			if strings.Contains(strings.ToUpper(dn), "M.E.DOC") && strings.TrimSpace(loc) != "" {
				dirs = append(dirs, strings.Trim(loc, `" `))
			}
		}
	}
	return append(dirs, `C:\Program Files\Medoc\Medoc`, `C:\Program Files (x86)\Medoc\Medoc`)
}

// LaunchMedoc starts ezvit.exe.
func LaunchMedoc(configured string) error {
	tried := []string{}
	for _, d := range medocDirs(configured) {
		p := filepath.Join(d, "ezvit.exe")
		tried = append(tried, d)
		if st, err := os.Stat(p); err == nil && !st.IsDir() {
			cmd := exec.Command(p)
			cmd.Dir = d
			if err := cmd.Start(); err != nil {
				return medoc.Errf(medoc.CodeMedocError, "Не вдалося запустити %s: %v", p, err)
			}
			_ = cmd.Process.Release()
			return nil
		}
	}
	return medoc.Errf(medoc.CodeNotFound, "Не знайдено ezvit.exe (перевірено: %s). Вкажіть теку M.E.Doc у medoc_dir файлу config.json", strings.Join(tried, "; "))
}

// RunUI shows the tray icon and blocks until «Вийти»; then calls onQuit.
func RunUI(version, dataDir, logPath string, onQuit func()) {
	systray.Run(func() {
		systray.SetIcon(TrayIcon())
		systray.SetTooltip(title + " " + version)
		hdr := systray.AddMenuItem(title+" "+version, "")
		hdr.Disable()
		systray.AddSeparator()
		mLog := systray.AddMenuItem("Відкрити журнал", "connector.log")
		mDir := systray.AddMenuItem("Відкрити теку програми", dataDir)
		systray.AddSeparator()
		mQuit := systray.AddMenuItem("Вийти", "Зупинити конектор")
		go func() {
			for {
				select {
				case <-mLog.ClickedCh:
					_ = exec.Command("notepad.exe", logPath).Start()
				case <-mDir.ClickedCh:
					_ = exec.Command("explorer.exe", dataDir).Start()
				case <-mQuit.ClickedCh:
					systray.Quit()
					return
				}
			}
		}()
	}, onQuit)
}
