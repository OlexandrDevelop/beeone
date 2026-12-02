// HiveFirm Конектор: lets the HiveFirm web page push documents into M.E.Doc
// installed on the same Windows PC (COM «MEDOC.ZApplication»).
// Protocol: docs/звітність/медове-стикування.md, «Протокол конектора (v1)» і «Протокол конектора v1.1».
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"time"

	"hivefirm/medoc-connector/internal/comole"
	"hivefirm/medoc-connector/internal/logx"
	"hivefirm/medoc-connector/internal/platform"
	"hivefirm/medoc-connector/internal/server"
	"hivefirm/medoc-connector/internal/sta"
)

var version = "1.1.0"

func main() {
	console := flag.Bool("console", false, "налагодження: журнал у stdout, без встановлення")
	uninstall := flag.Bool("uninstall", false, "вимкнути автозапуск (видалити HKCU Run\\HiveFirmMedoc)")
	flag.Parse()
	if *console {
		platform.AttachConsole()
	}
	os.Exit(run(*console, *uninstall))
}

func run(console, uninstall bool) int {
	dir, err := platform.DataDir()
	if err == nil {
		err = os.MkdirAll(dir, 0o755)
	}
	if err != nil {
		platform.ErrorBox("Не вдалося створити теку програми: " + err.Error())
		return 1
	}

	if uninstall {
		if err := platform.Uninstall(); err != nil {
			platform.ErrorBox("Не вдалося вимкнути автозапуск: " + err.Error())
			return 1
		}
		if !console {
			platform.Info("Автозапуск HiveFirm Конектора вимкнено. Теку " + dir + " можна видалити вручну.")
		}
		return 0
	}

	if !console && !platform.RunningInstalled(dir) {
		return install(dir)
	}

	var out io.Writer = os.Stdout
	logPath := filepath.Join(dir, "connector.log")
	if !console {
		rf, err := logx.Open(logPath, 5<<20)
		if err != nil {
			platform.ErrorBox("Не вдалося відкрити журнал: " + err.Error())
			return 1
		}
		defer rf.Close()
		out = rf
	}
	lg := log.New(out, "", log.LstdFlags|log.Lmicroseconds)

	ln, err := net.Listen("tcp", server.Addr)
	if err != nil {
		if v, ok := server.ProbeInfo(server.Addr, 3*time.Second); ok {
			lg.Printf("another connector %s is already running; exit", v)
			return 0
		}
		lg.Printf("listen %s: %v", server.Addr, err)
		platform.ErrorBox(fmt.Sprintf("Порт %d зайнятий іншою програмою — HiveFirm Конектор не може працювати.\n\n%v", server.Port, err))
		return 1
	}

	cfgPath := filepath.Join(dir, "config.json")
	cfg, err := server.LoadConfig(cfgPath)
	if err != nil {
		lg.Printf("config %s: %v (starting with an empty list)", cfgPath, err)
	}

	worker := sta.Start(comole.InitThread)
	srv := &server.Server{
		Version: version,
		Guard:   &server.Guard{Config: cfg, Ask: platform.Ask, Timeout: 60 * time.Second, Log: lg},
		COM:     worker,
		NewApp:  comole.NewApp,
		Launch:  func() error { return platform.LaunchMedoc(cfg.GetMedocDir()) },
		Log:     lg,
	}
	hs := srv.NewHTTPServer()
	lg.Printf("HiveFirm Конектор %s listening on %s (data %s)", version, server.Addr, dir)
	go func() {
		if err := hs.Serve(ln); err != nil && !errors.Is(err, http.ErrServerClosed) {
			lg.Printf("serve: %v", err)
		}
	}()

	platform.RunUI(version, dir, logPath, func() {
		lg.Printf("quit")
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		_ = hs.Shutdown(ctx)
	})
	return 0
}

// install handles the first run from a download folder: copy into
// %LOCALAPPDATA%\HiveFirm\Medoc, enable autorun, start the copy, exit.
func install(dir string) int {
	running, isRunning := server.ProbeInfo(server.Addr, 3*time.Second)
	if isRunning && running == version {
		platform.Info("HiveFirm Конектор вже встановлено і він працює (значок біля годинника).")
		return 0
	}
	dst, err := platform.Install(dir)
	if err != nil {
		platform.ErrorBox("Не вдалося встановити HiveFirm Конектор: " + err.Error())
		return 1
	}
	if isRunning {
		platform.Info(fmt.Sprintf("HiveFirm Конектор оновлено до версії %s.\n\nЗараз працює версія %s; нова почне працювати після перезапуску Windows "+
			"або після «Вийти» в меню значка біля годинника і повторного запуску цього файлу.", version, running))
		return 0
	}
	if err := platform.StartDetached(dst); err != nil {
		platform.ErrorBox("HiveFirm Конектор скопійовано в " + dir + ", але не вдалося запустити: " + err.Error())
		return 1
	}
	platform.Info("HiveFirm Конектор встановлено і запущено.\n\nВін працює біля годинника і запускатиметься разом з Windows.")
	return 0
}
