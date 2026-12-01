package sta

import (
	"errors"
	"sync"
	"testing"
	"time"
)

func TestSerialAndPanicSafe(t *testing.T) {
	w := Start(nil)
	var mu sync.Mutex
	running, peak := 0, 0
	var wg sync.WaitGroup
	for i := 0; i < 20; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_ = w.Do(func() {
				mu.Lock()
				running++
				if running > peak {
					peak = running
				}
				mu.Unlock()
				time.Sleep(time.Millisecond)
				mu.Lock()
				running--
				mu.Unlock()
			})
		}()
	}
	wg.Wait()
	if peak != 1 {
		t.Errorf("jobs ran in parallel: %d", peak)
	}
	if err := w.Do(func() { panic("boom") }); err == nil {
		t.Error("panic not reported")
	}
	ok := false
	if err := w.Do(func() { ok = true }); err != nil || !ok {
		t.Error("worker died after panic")
	}
}

func TestTryDoBusyAndInitErr(t *testing.T) {
	w := Start(nil)
	release, started := make(chan struct{}), make(chan struct{})
	go w.Do(func() { close(started); <-release })
	<-started
	if err := w.TryDo(func() {}, 20*time.Millisecond); !errors.Is(err, ErrBusy) {
		t.Errorf("want ErrBusy, got %v", err)
	}
	close(release)
	if err := w.TryDo(func() {}, time.Second); err != nil {
		t.Error(err)
	}
	bad := Start(func() error { return errors.New("CoInitializeEx failed") })
	if err := bad.Do(func() { t.Error("ran") }); err == nil {
		t.Error("init error lost")
	}
}
