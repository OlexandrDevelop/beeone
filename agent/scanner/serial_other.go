//go:build !linux && !windows

package scanner

import "errors"

// Enumerate: only Windows and Linux are supported.
func Enumerate() []string { return nil }

// Open is not supported on this OS.
func Open(string, int) (Port, error) { return nil, errors.New("serial ports are not supported") }
