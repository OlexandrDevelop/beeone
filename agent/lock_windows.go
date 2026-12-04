package main

import (
	"os"
	"path/filepath"
	"syscall"

	"beeone_app/agent/discovery"
)

// lock keeps one program per profile: the file is opened without sharing.
func lock(dir string) (func(), error) {
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, err
	}
	path, _ := syscall.UTF16PtrFromString(filepath.Join(dir, "lock"))
	h, err := syscall.CreateFile(path, syscall.GENERIC_READ|syscall.GENERIC_WRITE, 0, nil, syscall.OPEN_ALWAYS, syscall.FILE_ATTRIBUTE_NORMAL, 0)
	if err != nil {
		return nil, err
	}
	return func() { syscall.CloseHandle(h) }, nil
}

func rndisAddress() error { return discovery.AddAddress() }
