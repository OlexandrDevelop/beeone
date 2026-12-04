package scanner

import (
	"fmt"
	"syscall"
	"unsafe"
)

var (
	kernel32         = syscall.NewLazyDLL("kernel32.dll")
	procGetCommState = kernel32.NewProc("GetCommState")
	procSetCommState = kernel32.NewProc("SetCommState")
	procSetTimeouts  = kernel32.NewProc("SetCommTimeouts")
)

type dcb struct {
	DCBlength  uint32
	BaudRate   uint32
	Flags      uint32
	wReserved  uint16
	XonLim     uint16
	XoffLim    uint16
	ByteSize   byte
	Parity     byte
	StopBits   byte
	XonChar    byte
	XoffChar   byte
	ErrorChar  byte
	EofChar    byte
	EvtChar    byte
	wReserved1 uint16
}

type commTimeouts struct {
	ReadIntervalTimeout, ReadTotalTimeoutMultiplier, ReadTotalTimeoutConstant uint32
	WriteTotalTimeoutMultiplier, WriteTotalTimeoutConstant                    uint32
}

// Enumerate lists COM1…COM32 that can be opened.
func Enumerate() []string {
	var out []string
	for i := 1; i <= 32; i++ {
		name := fmt.Sprintf("COM%d", i)
		path, _ := syscall.UTF16PtrFromString(`\\.\` + name)
		h, err := syscall.CreateFile(path, syscall.GENERIC_READ, 0, nil, syscall.OPEN_EXISTING, 0, 0)
		if err == nil {
			syscall.CloseHandle(h)
			out = append(out, name)
		}
	}
	return out
}

type port struct{ h syscall.Handle }

func (p *port) Read(b []byte) (int, error) {
	var n uint32
	err := syscall.ReadFile(p.h, b, &n, nil)
	return int(n), err
}

func (p *port) Close() error { return syscall.CloseHandle(p.h) }

// Open opens COMn with 8N1 at the speed.
func Open(name string, baud int) (Port, error) {
	path, _ := syscall.UTF16PtrFromString(`\\.\` + name)
	h, err := syscall.CreateFile(path, syscall.GENERIC_READ|syscall.GENERIC_WRITE, 0, nil, syscall.OPEN_EXISTING, 0, 0)
	if err != nil {
		return nil, err
	}
	var d dcb
	d.DCBlength = uint32(unsafe.Sizeof(d))
	if r, _, e := procGetCommState.Call(uintptr(h), uintptr(unsafe.Pointer(&d))); r == 0 {
		syscall.CloseHandle(h)
		return nil, e
	}
	d.BaudRate, d.ByteSize, d.Parity, d.StopBits = uint32(baud), 8, 0, 0
	d.Flags = 1 // fBinary
	if r, _, e := procSetCommState.Call(uintptr(h), uintptr(unsafe.Pointer(&d))); r == 0 {
		syscall.CloseHandle(h)
		return nil, e
	}
	// wait for the first byte, then return what arrived within 50 ms
	t := commTimeouts{ReadIntervalTimeout: 50}
	procSetTimeouts.Call(uintptr(h), uintptr(unsafe.Pointer(&t)))
	return &port{h: h}, nil
}
