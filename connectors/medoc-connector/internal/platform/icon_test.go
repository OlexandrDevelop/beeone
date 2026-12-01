package platform

import (
	"bytes"
	"encoding/binary"
	"image/png"
	"testing"
)

func TestTrayIconIsValidICO(t *testing.T) {
	ico := TrayIcon()
	var hdr [3]uint16
	if err := binary.Read(bytes.NewReader(ico), binary.LittleEndian, &hdr); err != nil || hdr != [3]uint16{0, 1, 2} {
		t.Fatalf("header %v %v", hdr, err)
	}
	for i := 0; i < 2; i++ {
		e := ico[6+16*i:]
		size := binary.LittleEndian.Uint32(e[8:])
		off := binary.LittleEndian.Uint32(e[12:])
		img, err := png.Decode(bytes.NewReader(ico[off : off+size]))
		if err != nil || img.Bounds().Dx() != int(e[0]) {
			t.Errorf("entry %d: %v", i, err)
		}
	}
}
