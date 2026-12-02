package comole

import (
	"encoding/binary"
	"math"
	"testing"
)

func raw(vt uint16, val uint64) [16]byte {
	var r [16]byte
	binary.LittleEndian.PutUint16(r[0:2], vt)
	binary.LittleEndian.PutUint64(r[8:16], val)
	return r
}

func decimalRaw(scale, sign byte, hi uint32, lo uint64) [16]byte {
	r := raw(vtDecimal, lo)
	r[2], r[3] = scale, sign
	binary.LittleEndian.PutUint32(r[4:8], hi)
	return r
}

func TestVariantJSON(t *testing.T) {
	noStr := func() string { t.Fatal("bstr read for a non-string"); return "" }
	neg := func(n int64) uint64 { return uint64(n) }
	cases := []struct {
		name string
		in   [16]byte
		want any
	}{
		{"empty", raw(vtEmpty, 0), nil},
		{"null", raw(vtNull, 0), nil},
		{"error", raw(vtError, 0x80020004), nil},
		{"i1", raw(vtI1, 0xFF), int64(-1)},
		{"ui1", raw(vtUI1, 0xFF), int64(255)},
		{"i2", raw(vtI2, 0xFFFE), int64(-2)},
		{"ui2", raw(vtUI2, 0xFFFE), int64(65534)},
		{"i4", raw(vtI4, neg(-123456)&0xFFFFFFFF), int64(-123456)},
		{"i4 garbage high bits", raw(vtI4, 0xDEADBEEF_00000007), int64(7)},
		{"int", raw(vtInt, 42), int64(42)},
		{"ui4", raw(vtUI4, 0xFFFFFFFF), int64(4294967295)},
		{"uint", raw(vtUInt, 5), int64(5)},
		{"i8", raw(vtI8, neg(-9007199254740993)), int64(-9007199254740993)},
		{"ui8 small", raw(vtUI8, 77), int64(77)},
		{"ui8 huge", raw(vtUI8, math.MaxUint64), float64(math.MaxUint64)},
		{"r8", raw(vtR8, math.Float64bits(1234.56)), 1234.56},
		{"r8 nan", raw(vtR8, math.Float64bits(math.NaN())), nil},
		{"r8 inf", raw(vtR8, math.Float64bits(math.Inf(-1))), nil},
		{"r4", raw(vtR4, uint64(math.Float32bits(0.5))), 0.5},
		{"cy", raw(vtCY, 123456789), 12345.6789},
		{"cy negative", raw(vtCY, neg(-15000)), -1.5},
		{"cy small", raw(vtCY, 7), 0.0007},
		{"decimal", decimalRaw(2, 0, 0, 120050), 1200.50},
		{"decimal negative", decimalRaw(4, 0x80, 0, 5), -0.0005},
		{"decimal hi32", decimalRaw(0, 0, 1, 0), 18446744073709551616.0},
		{"decimal zero scale", decimalRaw(0, 0, 0, 15), 15.0},
		{"date", raw(vtDate, math.Float64bits(46357)), "2026-12-01"},
		{"datetime", raw(vtDate, math.Float64bits(46357.5)), "2026-12-01T12:00:00"},
		{"bool true", raw(vtBool, 0xFFFF), true},
		{"bool false", raw(vtBool, 0), false},
	}
	for _, c := range cases {
		got, ok := variantJSON(c.in, noStr)
		if !ok || got != c.want {
			t.Errorf("%s: got %#v (%v), want %#v", c.name, got, ok, c.want)
		}
	}
	if got, ok := variantJSON(raw(vtBSTR, 0), func() string { return "Видаткова накладна" }); !ok || got != "Видаткова накладна" {
		t.Errorf("bstr: %#v %v", got, ok)
	}
	for _, vt := range []uint16{vtDispatch, vtUnknown, vtVariant | vtByRef, vtI4 | vtByRef, vtI4 | vtArray} {
		if _, ok := variantJSON(raw(vt, 0), noStr); ok {
			t.Errorf("vt %#x must not be converted here", vt)
		}
	}
}
