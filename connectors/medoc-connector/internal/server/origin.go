package server

import (
	"log"
	"sync"
	"time"
)

// AskFunc shows «Дозволити сайту <origin> передавати документи в M.E.Doc?»
// and returns true for «Так».
type AskFunc func(origin string) bool

// Guard decides whether an Origin may use the connector. Unknown origins get
// a dialog; dialogs are shown one at a time; concurrent requests from the
// same origin share one dialog; the answer is remembered in Config.
type Guard struct {
	Config  *Config
	Ask     AskFunc
	Timeout time.Duration // how long a request waits for the dialog (60 s)
	Log     *log.Logger

	dialogMu sync.Mutex
	mu       sync.Mutex
	pending  map[string]chan struct{}
}

// Allowed reports whether origin is allowed, asking the user if needed.
func (g *Guard) Allowed(origin string) bool {
	o := NormOrigin(origin)
	if o == "" || o == "null" {
		return false
	}
	switch g.Config.Decision(o) {
	case 1:
		return true
	case -1:
		return false
	}
	if g.Ask == nil {
		return false
	}

	g.mu.Lock()
	if g.pending == nil {
		g.pending = map[string]chan struct{}{}
	}
	done, ok := g.pending[o]
	if !ok {
		done = make(chan struct{})
		g.pending[o] = done
		go g.ask(o, done)
	}
	g.mu.Unlock()

	timeout := g.Timeout
	if timeout <= 0 {
		timeout = 60 * time.Second
	}
	t := time.NewTimer(timeout)
	defer t.Stop()
	select {
	case <-done:
	case <-t.C:
		if g.Log != nil {
			g.Log.Printf("origin %s: no answer within %s", o, timeout)
		}
		return false
	}
	return g.Config.Decision(o) == 1
}

func (g *Guard) ask(o string, done chan struct{}) {
	defer func() {
		g.mu.Lock()
		delete(g.pending, o)
		g.mu.Unlock()
		close(done)
	}()
	g.dialogMu.Lock()
	defer g.dialogMu.Unlock()
	if g.Config.Decision(o) != 0 {
		return // answered in a dialog for the same origin meanwhile
	}
	allow := g.Ask(o)
	if g.Log != nil {
		g.Log.Printf("origin %s: user answered allow=%v", o, allow)
	}
	if err := g.Config.Remember(o, allow); err != nil && g.Log != nil {
		g.Log.Printf("config save: %v", err)
	}
}
