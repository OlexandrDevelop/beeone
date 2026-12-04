// mg-emulator runs the MG N707TS emulator of the tests (agent/emulator).
package main

import (
	"flag"
	"fmt"
	"net"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"

	"beeone_app/agent/emulator"
)

func main() {
	listen := flag.String("listen", "127.0.0.1:0", "HTTP address")
	ssdp := flag.String("ssdp", "", "SSDP UDP address (239.255.255.250:1900 joins the group; empty — no SSDP)")
	model := flag.String("model", "MG N707TS", "model")
	serial := flag.String("serial", "MG00000001", "serial number")
	fiscal := flag.String("fiscal-number", "4000000001", "fiscal number")
	operators := flag.String("operators", "1=", "operators: number=password, comma separated")
	offset := flag.Duration("clock-offset", 0, "offset of the clock")
	flag.Parse()

	ops := map[int]string{}
	for _, p := range strings.Split(*operators, ",") {
		if k, v, ok := strings.Cut(p, "="); ok {
			if n, err := strconv.Atoi(k); err == nil {
				ops[n] = v
			}
		}
	}
	emu := emulator.New(emulator.Options{Model: *model, Serial: *serial, FiscalNumber: *fiscal, Operators: ops, ClockOffset: *offset})
	l, err := net.Listen("tcp", *listen)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if *ssdp != "" {
		addr, err := net.ResolveUDPAddr("udp4", *ssdp)
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		var conn *net.UDPConn
		if addr.IP.IsMulticast() {
			conn, err = net.ListenMulticastUDP("udp4", nil, addr)
		} else {
			conn, err = net.ListenUDP("udp4", addr)
		}
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		fmt.Printf("SSDP %s\n", conn.LocalAddr())
		go emu.ServeSSDP(conn, l.Addr().String())
	}
	fmt.Printf("LISTEN %s\n", l.Addr())
	srv := &http.Server{Handler: emu, ReadHeaderTimeout: 10 * time.Second}
	srv.Serve(l)
}
