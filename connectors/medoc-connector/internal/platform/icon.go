package platform

import (
	"bytes"
	"encoding/binary"
	"image"
	"image/color"
	"image/png"
)

// TrayIcon returns a small .ico (PNG-compressed 16×16 and 32×32 images):
// an amber honeycomb cell with a white «H».
func TrayIcon() []byte {
	sizes := []int{16, 32}
	var pngs [][]byte
	for _, s := range sizes {
		pngs = append(pngs, drawIcon(s))
	}
	var b bytes.Buffer
	le := binary.LittleEndian
	_ = binary.Write(&b, le, [3]uint16{0, 1, uint16(len(sizes))})
	offset := 6 + 16*len(sizes)
	for i, s := range sizes {
		b.WriteByte(byte(s))
		b.WriteByte(byte(s))
		b.WriteByte(0)                       // colours
		b.WriteByte(0)                       // reserved
		_ = binary.Write(&b, le, uint16(1))  // planes
		_ = binary.Write(&b, le, uint16(32)) // bpp
		_ = binary.Write(&b, le, uint32(len(pngs[i])))
		_ = binary.Write(&b, le, uint32(offset))
		offset += len(pngs[i])
	}
	for _, p := range pngs {
		b.Write(p)
	}
	return b.Bytes()
}

func drawIcon(s int) []byte {
	img := image.NewNRGBA(image.Rect(0, 0, s, s))
	amber := color.NRGBA{0xF2, 0xA9, 0x00, 0xFF}
	dark := color.NRGBA{0x8A, 0x5A, 0x00, 0xFF}
	white := color.NRGBA{0xFF, 0xFF, 0xFF, 0xFF}
	f := float64(s)
	// Hexagon with flat left/right sides: |x-c| <= w and |y-c| <= h - |x-c|/2.
	c := f/2 - 0.5
	for y := 0; y < s; y++ {
		for x := 0; x < s; x++ {
			dx, dy := abs(float64(x)-c), abs(float64(y)-c)
			if dx <= f*0.46 && dy <= f*0.5-dx*0.5 {
				col := amber
				if dx > f*0.40 || dy > f*0.5-dx*0.5-f*0.07 {
					col = dark
				}
				img.SetNRGBA(x, y, col)
			}
		}
	}
	// «H»
	t := max(1, s/8)
	x0, x1 := s*5/16, s*11/16-t
	y0, y1 := s*5/16, s*11/16
	for y := y0; y < y1; y++ {
		for k := 0; k < t; k++ {
			img.SetNRGBA(x0+k, y, white)
			img.SetNRGBA(x1+k, y, white)
		}
	}
	for x := x0; x < x1+t; x++ {
		for k := 0; k < t; k++ {
			img.SetNRGBA(x, (y0+y1)/2-t/2+k, white)
		}
	}
	var b bytes.Buffer
	_ = png.Encode(&b, img)
	return b.Bytes()
}

func abs(v float64) float64 {
	if v < 0 {
		return -v
	}
	return v
}
