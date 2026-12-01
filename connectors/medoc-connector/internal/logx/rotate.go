// Package logx is a size-rotated log file (connector.log → connector.log.1).
package logx

import (
	"os"
	"sync"
)

// Rotating is an io.Writer that renames the file to <path>.1 once it grows
// over Max bytes and starts a new one.
type Rotating struct {
	Path string
	Max  int64

	mu   sync.Mutex
	f    *os.File
	size int64
}

// Open opens (appends to) path.
func Open(path string, max int64) (*Rotating, error) {
	r := &Rotating{Path: path, Max: max}
	if err := r.open(); err != nil {
		return nil, err
	}
	return r, nil
}

func (r *Rotating) open() error {
	f, err := os.OpenFile(r.Path, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644)
	if err != nil {
		return err
	}
	st, err := f.Stat()
	if err != nil {
		f.Close()
		return err
	}
	r.f, r.size = f, st.Size()
	return nil
}

func (r *Rotating) Write(p []byte) (int, error) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.f != nil && r.Max > 0 && r.size+int64(len(p)) > r.Max {
		r.f.Close()
		r.f = nil
		old := r.Path + ".1"
		_ = os.Remove(old)
		_ = os.Rename(r.Path, old)
		if err := r.open(); err != nil {
			return 0, err
		}
	}
	if r.f == nil {
		if err := r.open(); err != nil {
			return 0, err
		}
	}
	n, err := r.f.Write(p)
	r.size += int64(n)
	return n, err
}

// Close closes the file.
func (r *Rotating) Close() error {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.f == nil {
		return nil
	}
	err := r.f.Close()
	r.f = nil
	return err
}
