// Package discovery finds the MG fiscal device without settings (А2 of docs/роздріб/програма-каси.md).
//
// Order: the last known address; the fixed address 192.168.8.2 (adding an address of 192.168.8.0/24 to
// the RNDIS adapter when the PC has none); SSDP M-SEARCH for «Хелп Мікро» devices in all networks of the
// PC; every candidate is checked with GET /cgi/state (JSON with model, serial, FskMode).
package discovery

import (
	"context"
	"errors"
	"net"
	"net/url"
	"sort"
	"strings"
	"sync"
	"time"

	"beeone_app/agent/mg"
)

// FixedAddress of the device over USB-RNDIS or a direct cable.
const FixedAddress = "192.168.8.2"

// HostAddress is added to the RNDIS adapter: the gateway of the fixed parameters of the device
// (operation manual 467261.001 ПЕ, test 8: 192.168.8.2/24, gateway 192.168.8.1).
const HostAddress = "192.168.8.1/24"

// SSDPMulticast is the SSDP group address.
const SSDPMulticast = "239.255.255.250:1900"

// SSDPTypes are the search targets of the protocol PDF (help-micro devices).
var SSDPTypes = []string{"urn:help-micro.kiev.ua:device:webdev:1", "urn:help-micro.kiev.ua:device:uafpn:1"}

// Checked is one checked address for the journal (agent.discover).
type Checked struct {
	Address string `json:"address"`
	Source  string `json:"source"`
	Result  string `json:"result"`
	Ms      int64  `json:"ms"`
	Serial  string `json:"serial,omitempty"`
	Model   string `json:"model,omitempty"`
}

// Device is a found device.
type Device struct {
	Address      string         `json:"address"`
	Model        string         `json:"model,omitempty"`
	Serial       string         `json:"serial,omitempty"`
	FiscalNumber string         `json:"fiscal_number,omitempty"`
	State        mg.State       `json:"state,omitempty"`
	Creds        mg.Credentials `json:"-"`
	// AuthRequired: the device answers with Digest realm HTROM but no credentials fit.
	AuthRequired bool `json:"auth_required,omitempty"`
}

// Result of one search.
type Result struct {
	Checked []Checked `json:"checked"`
	Found   []Device  `json:"found"`
	RNDIS   string    `json:"rndis,omitempty"`
}

// Finder holds the parameters of the search.
type Finder struct {
	Fixed       []string
	SSDPTargets []string
	SSDPWait    time.Duration
	Timeout     time.Duration
	// Credentials returns the credentials to try, in order.
	Credentials func() []mg.Credentials
	// OnExchange receives the requests to the device for the journal.
	OnExchange func(mg.Exchange)
	// EnsureRNDIS adds an address of 192.168.8.0/24 to the RNDIS adapter; "" when nothing was done.
	EnsureRNDIS func() (string, error)
}

// NewFinder returns the finder with the documented defaults.
func NewFinder() *Finder {
	return &Finder{Fixed: []string{FixedAddress}, SSDPTargets: []string{SSDPMulticast}, SSDPWait: 1500 * time.Millisecond,
		Timeout: 1500 * time.Millisecond, EnsureRNDIS: EnsureRNDIS}
}

// Find runs А2: last address, fixed address, SSDP; each candidate is checked once.
func (f *Finder) Find(ctx context.Context, last string) Result {
	var res Result
	type cand struct{ address, source string }
	var cands []cand
	seen := map[string]bool{}
	add := func(address, source string) {
		address = normalize(address)
		if address != "" && !seen[address] {
			seen[address] = true
			cands = append(cands, cand{address, source})
		}
	}
	add(last, "last")
	if f.EnsureRNDIS != nil && !hasLocalNet("192.168.8.") {
		if note, err := f.EnsureRNDIS(); err != nil {
			res.RNDIS = "error: " + err.Error()
		} else {
			res.RNDIS = note
		}
	}
	for _, a := range f.Fixed {
		add(a, "fixed")
	}
	// SSDP runs while the known addresses are checked.
	ssdp := make(chan []string, 1)
	go func() { ssdp <- Search(ctx, f.SSDPTargets, f.SSDPWait) }()
	check := func(c cand) {
		start := time.Now()
		dev, err := f.Probe(ctx, c.address)
		ch := Checked{Address: c.address, Source: c.source, Ms: time.Since(start).Milliseconds()}
		switch {
		case err == nil:
			ch.Result, ch.Serial, ch.Model = "found", dev.Serial, dev.Model
			res.Found = append(res.Found, dev)
		case errors.Is(err, mg.ErrUnauthorized):
			ch.Result = "auth_required"
			res.Found = append(res.Found, dev)
		default:
			ch.Result = err.Error()
		}
		res.Checked = append(res.Checked, ch)
	}
	for _, c := range cands {
		check(c)
	}
	for _, a := range <-ssdp {
		if a = normalize(a); a != "" && !seen[a] {
			seen[a] = true
			check(cand{a, "ssdp"})
		}
	}
	return res
}

func normalize(address string) string {
	address = strings.TrimSpace(address)
	address = strings.TrimPrefix(strings.TrimPrefix(address, "http://"), "https://")
	address = strings.TrimRight(address, "/")
	if h, p, err := net.SplitHostPort(address); err == nil && p == "80" {
		return h
	}
	return address
}

// Probe checks one address with GET /cgi/state, trying the credentials in order.
func (f *Finder) Probe(ctx context.Context, address string) (Device, error) {
	creds := []mg.Credentials{{Operator: 1}}
	if f.Credentials != nil {
		creds = f.Credentials()
	}
	dev := Device{Address: address}
	unauthorized := false
	for _, cr := range creds {
		c := mg.New(address, cr, f.Timeout)
		c.OnExchange = f.OnExchange
		pctx, cancel := context.WithTimeout(ctx, f.Timeout)
		st, err := c.GetState(pctx)
		cancel()
		if err == nil {
			dev.Model, dev.Serial, dev.State, dev.Creds = st.Model(), st.Serial(), st, cr
			fctx, cancel := context.WithTimeout(ctx, f.Timeout)
			dev.FiscalNumber = c.FiscalNumber(fctx, dev.Serial)
			cancel()
			return dev, nil
		}
		if errors.Is(err, mg.ErrUnauthorized) && c.Realm() == "HTROM" {
			unauthorized = true
			continue
		}
		if errors.Is(err, mg.ErrUnauthorized) {
			return dev, mg.ErrNotMG
		}
		return dev, err
	}
	if unauthorized {
		dev.AuthRequired = true
		return dev, mg.ErrUnauthorized
	}
	return dev, mg.ErrNotMG
}

// Choose picks the device whose serial is known; otherwise the first by address. ok=false means
// the page must offer the choice by serial numbers.
func Choose(found []Device, serial string) (Device, bool) {
	var usable []Device
	for _, d := range found {
		if d.Serial != "" && d.Serial == serial {
			return d, true
		}
		usable = append(usable, d)
	}
	if len(usable) == 0 {
		return Device{}, false
	}
	sort.SliceStable(usable, func(i, j int) bool { return lessAddress(usable[i].Address, usable[j].Address) })
	return usable[0], len(usable) == 1
}

func lessAddress(a, b string) bool {
	ha, _, err := net.SplitHostPort(a)
	if err != nil {
		ha = a
	}
	hb, _, err := net.SplitHostPort(b)
	if err != nil {
		hb = b
	}
	ia, ib := net.ParseIP(ha).To4(), net.ParseIP(hb).To4()
	if ia != nil && ib != nil && !ia.Equal(ib) {
		for i := range ia {
			if ia[i] != ib[i] {
				return ia[i] < ib[i]
			}
		}
	}
	return a < b
}

func hasLocalNet(prefix string) bool {
	addrs, err := net.InterfaceAddrs()
	if err != nil {
		return false
	}
	for _, a := range addrs {
		if n, ok := a.(*net.IPNet); ok && strings.HasPrefix(n.IP.String(), prefix) {
			return true
		}
	}
	return false
}

// Search sends M-SEARCH to the targets (the multicast group through every IPv4 interface, or a
// unicast address) and returns the addresses of the answering «Хелп Мікро» devices.
func Search(ctx context.Context, targets []string, wait time.Duration) []string {
	var (
		mu  sync.Mutex
		out []string
		wg  sync.WaitGroup
	)
	seen := map[string]bool{}
	for _, target := range targets {
		dst, err := net.ResolveUDPAddr("udp4", target)
		if err != nil {
			continue
		}
		locals := []string{""}
		if dst.IP.IsMulticast() {
			locals = localIPv4()
		}
		for _, local := range locals {
			wg.Add(1)
			go func(local string) {
				defer wg.Done()
				for _, a := range searchOne(ctx, local, dst, wait) {
					mu.Lock()
					if !seen[a] {
						seen[a] = true
						out = append(out, a)
					}
					mu.Unlock()
				}
			}(local)
		}
	}
	wg.Wait()
	return out
}

func localIPv4() []string {
	var out []string
	ifaces, _ := net.Interfaces()
	for _, ifc := range ifaces {
		if ifc.Flags&net.FlagUp == 0 || ifc.Flags&net.FlagMulticast == 0 {
			continue
		}
		addrs, _ := ifc.Addrs()
		for _, a := range addrs {
			if n, ok := a.(*net.IPNet); ok && n.IP.To4() != nil {
				out = append(out, n.IP.String())
			}
		}
	}
	if len(out) == 0 {
		out = []string{""}
	}
	return out
}

func searchOne(ctx context.Context, local string, dst *net.UDPAddr, wait time.Duration) []string {
	laddr := &net.UDPAddr{}
	if local != "" {
		laddr.IP = net.ParseIP(local)
	}
	conn, err := net.ListenUDP("udp4", laddr)
	if err != nil {
		return nil
	}
	defer conn.Close()
	for _, st := range SSDPTypes {
		msg := "M-SEARCH * HTTP/1.1\r\nHost:239.255.255.250:1900\r\nST:" + st + "\r\nMan:\"ssdp:discover\"\r\nMX:1\r\n\r\n"
		conn.WriteToUDP([]byte(msg), dst)
	}
	deadline := time.Now().Add(wait)
	if d, ok := ctx.Deadline(); ok && d.Before(deadline) {
		deadline = d
	}
	conn.SetReadDeadline(deadline)
	var out []string
	buf := make([]byte, 2048)
	for {
		n, from, err := conn.ReadFromUDP(buf)
		if err != nil {
			return out
		}
		if a := parseSSDP(string(buf[:n]), from); a != "" {
			out = append(out, a)
		}
	}
}

// parseSSDP returns the device address of an answer «HTTP/1.1 200 OK» of a help-micro type.
func parseSSDP(msg string, from *net.UDPAddr) string {
	if !strings.HasPrefix(msg, "HTTP/1.1 200 OK\r\n") {
		return ""
	}
	headers := map[string]string{}
	for _, line := range strings.Split(msg, "\r\n")[1:] {
		if i := strings.IndexByte(line, ':'); i > 0 {
			headers[strings.ToUpper(strings.TrimSpace(line[:i]))] = strings.TrimSpace(line[i+1:])
		}
	}
	if !strings.Contains(headers["ST"]+headers["USN"], "help-micro") {
		return ""
	}
	host := from.IP.String()
	if loc, err := url.Parse(headers["LOCATION"]); err == nil && loc.Host != "" {
		h, p, err := net.SplitHostPort(loc.Host)
		if err != nil {
			h, p = loc.Host, ""
		}
		if ip := net.ParseIP(h); ip == nil || ip.IsUnspecified() {
			h = host
		}
		if p != "" && p != "80" {
			return net.JoinHostPort(h, p)
		}
		return h
	}
	return host
}
