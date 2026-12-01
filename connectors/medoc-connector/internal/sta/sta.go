// Package sta runs all COM work on one goroutine locked to an OS thread
// (a single-threaded apartment). HTTP handlers submit jobs over a channel.
package sta

import (
	"errors"
	"fmt"
	"runtime"
	"time"
)

// ErrBusy is returned by TryDo when the worker did not take the job in time.
var ErrBusy = errors.New("COM-потік зайнятий іншою операцією")

// Worker owns the COM thread.
type Worker struct {
	jobs    chan func()
	initErr error
}

// Start launches the worker. init runs first on the locked thread
// (CoInitializeEx); if it fails every job returns that error.
func Start(init func() error) *Worker {
	w := &Worker{jobs: make(chan func())}
	ready := make(chan struct{})
	go func() {
		runtime.LockOSThread()
		if init != nil {
			w.initErr = init()
		}
		close(ready)
		for job := range w.jobs {
			job()
		}
	}()
	<-ready
	return w
}

// Do runs fn on the COM thread and waits for it.
func (w *Worker) Do(fn func()) error {
	if w.initErr != nil {
		return w.initErr
	}
	done := make(chan struct{})
	var perr error
	w.jobs <- wrap(fn, done, &perr)
	<-done
	return perr
}

// wrap turns a panic inside a job into an error so the COM thread survives.
func wrap(fn func(), done chan struct{}, perr *error) func() {
	return func() {
		defer close(done)
		defer func() {
			if r := recover(); r != nil {
				*perr = fmt.Errorf("внутрішня помилка конектора: %v", r)
			}
		}()
		fn()
	}
}

// TryDo is Do that gives up with ErrBusy if the worker does not pick the job
// up within wait (e.g. a long push is running).
func (w *Worker) TryDo(fn func(), wait time.Duration) error {
	if w.initErr != nil {
		return w.initErr
	}
	done := make(chan struct{})
	var perr error
	t := time.NewTimer(wait)
	defer t.Stop()
	select {
	case w.jobs <- wrap(fn, done, &perr):
	case <-t.C:
		return ErrBusy
	}
	<-done
	return perr
}
