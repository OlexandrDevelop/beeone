package scanner

import (
	"os"
	"path/filepath"
	"syscall"
	"unsafe"
)

// Enumerate lists the serial ports of Linux.
func Enumerate() []string {
	var out []string
	for _, pattern := range []string{"/dev/ttyUSB*", "/dev/ttyACM*", "/dev/ttyS*"} {
		matches, _ := filepath.Glob(pattern)
		for _, m := range matches {
			// ttyS without hardware has no "device" link in sysfs
			if filepath.Base(filepath.Dir(m)) == "dev" && len(filepath.Base(m)) > 4 && filepath.Base(m)[:4] == "ttyS" {
				if _, err := os.Stat("/sys/class/tty/" + filepath.Base(m) + "/device/driver"); err != nil {
					continue
				}
			}
			out = append(out, m)
		}
	}
	return out
}

// cbaud is CBAUD of the termios of Linux (not exported by syscall).
const cbaud = 0x100f

var speeds = map[int]uint32{9600: syscall.B9600, 19200: syscall.B19200, 38400: syscall.B38400, 57600: syscall.B57600, 115200: syscall.B115200}

// Open opens the port in raw mode, 8N1.
func Open(path string, baud int) (Port, error) {
	fd, err := syscall.Open(path, syscall.O_RDWR|syscall.O_NOCTTY|syscall.O_NONBLOCK|syscall.O_CLOEXEC, 0)
	if err != nil {
		return nil, err
	}
	var t syscall.Termios
	if _, _, e := syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), syscall.TCGETS, uintptr(unsafe.Pointer(&t))); e != 0 {
		syscall.Close(fd)
		return nil, e
	}
	speed := speeds[baud]
	t.Iflag &^= syscall.IGNBRK | syscall.BRKINT | syscall.PARMRK | syscall.ISTRIP | syscall.INLCR | syscall.IGNCR | syscall.ICRNL | syscall.IXON
	t.Oflag &^= syscall.OPOST
	t.Lflag &^= syscall.ECHO | syscall.ECHONL | syscall.ICANON | syscall.ISIG | syscall.IEXTEN
	t.Cflag &^= syscall.CSIZE | syscall.PARENB | cbaud | syscall.CSTOPB
	t.Cflag |= syscall.CS8 | syscall.CREAD | syscall.CLOCAL | speed
	t.Ispeed, t.Ospeed = speed, speed
	t.Cc[syscall.VMIN], t.Cc[syscall.VTIME] = 1, 0
	if _, _, e := syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), syscall.TCSETS, uintptr(unsafe.Pointer(&t))); e != 0 {
		syscall.Close(fd)
		return nil, e
	}
	// os.File polls the non-blocking descriptor, so Close interrupts a pending Read.
	return os.NewFile(uintptr(fd), path), nil
}
