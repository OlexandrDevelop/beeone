// HiveFirm Kasa — the cash program (localhost agent) of the cashier workplace.
//
// Source: docs/роздріб/програма-каси.md; the task tasks/роздріб/ROZ-308-pos-agent-program.md.
// One static executable for Windows and Linux: the local HTTP interface for the page, the MG driver
// («Хелп Мікро»), COM scanners, the journal and the updates.
package main

import (
	"context"
	"flag"
	"fmt"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"beeone_app/agent/core"
	"beeone_app/agent/discovery"
	"beeone_app/agent/hf"
	"beeone_app/agent/install"
	"beeone_app/agent/scanner"
	"beeone_app/agent/server"
	"beeone_app/agent/update"
)

// version is set by build.sh: -X main.version=<the version of the server>.
var version = "0.0.0-dev"

func split(s string) []string {
	var out []string
	for _, p := range strings.Split(s, ",") {
		if p = strings.TrimSpace(p); p != "" && p != "none" {
			out = append(out, p)
		}
	}
	return out
}

func main() {
	if len(os.Args) > 1 {
		switch os.Args[1] {
		case "version", "--version":
			fmt.Println(version)
			return
		case "install":
			exit(install.Run())
			return
		case "install-system":
			exit(install.System())
			return
		case "rndis-address":
			exit(rndisAddress())
			return
		}
	}
	if install.Needed() {
		exit(install.Run())
		return
	}
	if path := update.Override(version, core.Newer); path != "" {
		exit(update.Exec(path))
		return
	}
	run(os.Args[1:])
}

func exit(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(args []string) {
	fs := flag.NewFlagSet("beeone-kasa", flag.ExitOnError)
	config, _ := os.UserConfigDir()
	dataDir := fs.String("data-dir", filepath.Join(config, "HiveFirm", "Kasa"), "state, key and journal of the program")
	port := fs.Int("port", server.FirstPort, "first port")
	portLast := fs.Int("port-last", server.LastPort, "last port")
	site := fs.String("site", "", "HiveFirm site (otherwise the site of the first pairing)")
	fixed := fs.String("fixed", discovery.FixedAddress, "fixed addresses of the device, comma separated")
	ssdp := fs.String("ssdp", discovery.SSDPMulticast, "SSDP targets, comma separated")
	ssdpWait := fs.Duration("ssdp-wait", 1500*time.Millisecond, "SSDP answer time")
	probe := fs.Duration("probe-timeout", 1500*time.Millisecond, "timeout of the check of one address")
	deviceTimeout := fs.Duration("device-timeout", 30*time.Second, "timeout of a request to the device")
	flush := fs.Duration("flush-interval", 5*time.Second, "interval of sending the journal")
	heartbeat := fs.Duration("heartbeat-interval", time.Minute, "interval of the heartbeat")
	serial := fs.String("serial-ports", "auto", "COM ports of the scanners: auto, none or a comma separated list")
	noUpdate := fs.Bool("no-update", false, "do not update from the server")
	noRNDIS := fs.Bool("no-rndis", false, "do not add the address of the RNDIS network")
	fs.Parse(args)

	unlock, err := lock(*dataDir)
	if err != nil {
		fmt.Fprintln(os.Stderr, "HiveFirm Kasa is already running:", err)
		os.Exit(2)
	}
	defer unlock()

	finder := discovery.NewFinder()
	finder.Fixed, finder.SSDPTargets, finder.SSDPWait, finder.Timeout = split(*fixed), split(*ssdp), *ssdpWait, *probe
	if *noRNDIS {
		finder.EnsureRNDIS = nil
	}
	c, err := core.New(core.Options{Version: version, DataDir: *dataDir, Site: *site, Finder: finder, FlushInterval: *flush,
		HeartbeatInterval: *heartbeat, DeviceTimeout: *deviceTimeout, AutoUpdate: !*noUpdate,
		Update: func(ctx context.Context, srv *hf.Client) error { return update.Apply(ctx, srv, version) }})
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	listener, bound, err := server.Listen(*port, *portLast)
	if err != nil {
		c.J.Error("agent.start", "Немає вільного порту програми каси", map[string]any{"error": err.Error()})
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	srv := server.New(c, bound)
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	c.Start(ctx)
	if *serial != "none" {
		hub := &scanner.Hub{
			Exclude: func(string) bool { return false }, // RS-232 connection of the device is the second phase
			OnScan: func(port, code string) {
				c.Broadcast(map[string]any{"type": "scan", "port": port, "code": code})
			},
			OnPort: func(port string, baud int, err error) {
				if err != nil {
					c.J.Warn("agent.scanner", "Порт сканера не відкрито: "+err.Error(), map[string]any{"port": port})
				} else {
					c.J.Info("agent.scanner", "Порт сканера відкрито", map[string]any{"port": port, "baud": baud})
				}
			},
		}
		if *serial != "auto" {
			ports := split(*serial)
			hub.Ports = func() []string { return ports }
		}
		go hub.Run(ctx, 10*time.Second)
	}
	fmt.Printf("LISTEN 127.0.0.1:%d\n", bound)
	go srv.Serve(listener)
	<-ctx.Done()
	c.J.Info("agent.stop", "Програма каси зупинена", nil)
	shutdown, done := context.WithTimeout(context.Background(), 3*time.Second)
	c.Flush(shutdown)
	done()
	listener.Close()
	c.J.Close()
}
