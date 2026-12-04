package discovery

import (
	"context"
	"net"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"beeone_app/agent/emulator"
	"beeone_app/agent/mg"
)

func TestSearchAndProbe(t *testing.T) {
	emu := emulator.New(emulator.Options{Serial: "MG9"})
	srv := httptest.NewServer(emu)
	defer srv.Close()
	addr := strings.TrimPrefix(srv.URL, "http://")
	udp, _ := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	defer udp.Close()
	go emu.ServeSSDP(udp, addr)
	f := &Finder{Fixed: []string{"127.0.0.1:1"}, SSDPTargets: []string{udp.LocalAddr().String()}, SSDPWait: 300 * time.Millisecond,
		Timeout: 500 * time.Millisecond, Credentials: func() []mg.Credentials { return []mg.Credentials{{Operator: 1}} }}
	res := f.Find(context.Background(), "")
	if len(res.Found) != 1 || res.Found[0].Address != addr || res.Found[0].Serial != "MG9" || len(res.Checked) != 2 {
		t.Fatalf("%+v", res)
	}
	if dev, ok := Choose(append(res.Found, Device{Address: "10.0.0.1", Serial: "X"}), "MG9"); !ok || dev.Serial != "MG9" {
		t.Fatal("known serial wins")
	}
	if _, ok := Choose([]Device{{Address: "10.0.0.9", Serial: "A"}, {Address: "10.0.0.10", Serial: "B"}}, ""); ok {
		t.Fatal("two unknown devices need a choice")
	}
}

func TestParseSSDP(t *testing.T) {
	from := &net.UDPAddr{IP: net.IPv4(192, 168, 8, 2), Port: 1900}
	if a := parseSSDP("HTTP/1.1 200 OK\r\nST: urn:help-micro.kiev.ua:device:webdev:1\r\nLOCATION: http://192.168.8.2:80/\r\n\r\n", from); a != "192.168.8.2" {
		t.Fatal(a)
	}
	if a := parseSSDP("HTTP/1.1 200 OK\r\nST: upnp:rootdevice\r\nLOCATION: http://192.168.8.3/\r\n\r\n", from); a != "" {
		t.Fatal("not a help-micro device")
	}
}
