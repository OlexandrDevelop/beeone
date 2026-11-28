// Package scanner reads barcodes of serial (COM, USB-COM) scanners.
//
// Source: docs/роздріб/програма-каси.md «Сканери»: the program opens all serial ports that are not the
// fiscal device with the typical parameters (9600 8N1, then 115200); a line up to CR/LF is a barcode and
// goes to the page as the event scan.
package scanner

import (
	"context"
	"io"
	"sync"
	"time"
)

// Bauds tried in order.
var Bauds = []int{9600, 115200}

// Port is an open serial port.
type Port interface {
	io.ReadCloser
}

// Hub watches the ports.
type Hub struct {
	// Ports returns the candidate ports (Enumerate by default).
	Ports func() []string
	// Exclude tells whether the port is the fiscal device.
	Exclude func(string) bool
	// OnScan receives a barcode.
	OnScan func(port, code string)
	// OnPort reports an opened port or an error (journal).
	OnPort func(port string, baud int, err error)

	mu   sync.Mutex
	open map[string]bool
}

// Run rescans the ports every interval (USB-COM scanners come and go).
func (h *Hub) Run(ctx context.Context, interval time.Duration) {
	h.open = map[string]bool{}
	if h.Ports == nil {
		h.Ports = Enumerate
	}
	for {
		for _, p := range h.Ports() {
			if h.Exclude != nil && h.Exclude(p) {
				continue
			}
			h.mu.Lock()
			busy := h.open[p]
			if !busy {
				h.open[p] = true
			}
			h.mu.Unlock()
			if !busy {
				go h.watch(ctx, p)
			}
		}
		select {
		case <-ctx.Done():
			return
		case <-time.After(interval):
		}
	}
}

func (h *Hub) watch(ctx context.Context, path string) {
	defer func() {
		h.mu.Lock()
		delete(h.open, path)
		h.mu.Unlock()
	}()
	for i := 0; ctx.Err() == nil; i++ {
		baud := Bauds[i%len(Bauds)]
		port, err := Open(path, baud)
		if h.OnPort != nil && (err != nil || i < len(Bauds)) {
			h.OnPort(path, baud, err)
		}
		if err != nil {
			return
		}
		garbage := h.read(ctx, path, port)
		port.Close()
		if !garbage {
			return
		}
	}
}

// read returns true when the data look like a wrong speed (non-printable bytes).
func (h *Hub) read(ctx context.Context, path string, port Port) bool {
	done := make(chan struct{})
	defer close(done)
	go func() {
		select {
		case <-ctx.Done():
			port.Close()
		case <-done:
		}
	}()
	var line []byte
	buf := make([]byte, 256)
	bad := 0
	for {
		n, err := port.Read(buf)
		for _, b := range buf[:n] {
			switch {
			case b == '\r' || b == '\n':
				if len(line) > 0 && h.OnScan != nil {
					h.OnScan(path, string(line))
				}
				line = line[:0]
			case b >= 0x20 && b < 0x7f:
				line = append(line, b)
			default:
				bad++
			}
		}
		if bad > 8 {
			return true
		}
		if len(line) > 512 {
			line = line[:0]
		}
		if err != nil {
			return false
		}
	}
}
