package comole

// Conversion of VARIANT values read from M.E.Doc into JSON values. This file
// has no build tag: the conversion works on the raw bytes of a VARIANT, so it
// is unit-tested on any OS; the Windows side only feeds it the memory.

import (
	"encoding/binary"
	"math"
	"math/big"
	"strconv"

	"beeone_app/medoc-connector/internal/medoc"
)

// VARTYPE values (oleauto.h / wtypes.h).
const (
	vtEmpty    = 0
	vtNull     = 1
	vtI2       = 2
	vtI4       = 3
	vtR4       = 4
	vtR8       = 5
	vtCY       = 6
	vtDate     = 7
	vtBSTR     = 8
	vtDispatch = 9
	vtError    = 10
	vtBool     = 11
	vtVariant  = 12
	vtUnknown  = 13
	vtDecimal  = 14
	vtI1       = 16
	vtUI1      = 17
	vtUI2      = 18
	vtUI4      = 19
	vtI8       = 20
	vtUI8      = 21
	vtInt      = 22
	vtUInt     = 23
	vtArray    = 0x2000
	vtByRef    = 0x4000
)

// variantJSON converts the first 16 bytes of a VARIANT (identical on 386 and
// amd64: vt, 3 reserved words, 8 bytes of value; DECIMAL spans all 16) into
// nil, string, int64, float64 or bool. bstr reads a VT_BSTR. ok == false:
// the type is not converted here (objects, arrays, by-reference values).
func variantJSON(raw [16]byte, bstr func() string) (v any, ok bool) {
	vt := binary.LittleEndian.Uint16(raw[0:2])
	val := binary.LittleEndian.Uint64(raw[8:16])
	switch vt {
	case vtEmpty, vtNull, vtError:
		return nil, true
	case vtI1:
		return int64(int8(val)), true
	case vtUI1:
		return int64(uint8(val)), true
	case vtI2:
		return int64(int16(val)), true
	case vtUI2:
		return int64(uint16(val)), true
	case vtI4, vtInt:
		return int64(int32(val)), true
	case vtUI4, vtUInt:
		return int64(uint32(val)), true
	case vtI8:
		return int64(val), true
	case vtUI8:
		if val > math.MaxInt64 {
			return float64(val), true
		}
		return int64(val), true
	case vtR4:
		return finite(float64(math.Float32frombits(uint32(val)))), true
	case vtR8:
		return finite(math.Float64frombits(val)), true
	case vtCY:
		return cyFloat(int64(val)), true
	case vtDecimal:
		return decimalFloat(raw[2], raw[3], binary.LittleEndian.Uint32(raw[4:8]), val), true
	case vtDate:
		return medoc.OADateJSON(math.Float64frombits(val)), true
	case vtBool:
		return uint16(val) != 0, true
	case vtBSTR:
		return bstr(), true
	}
	return nil, false
}

// finite turns NaN and ±Inf (not valid JSON) into nil.
func finite(f float64) any {
	if math.IsNaN(f) || math.IsInf(f, 0) {
		return nil
	}
	return f
}

// cyFloat converts CURRENCY (int64 scaled by 10 000) to the nearest float64.
func cyFloat(cy int64) float64 {
	return decimalString(new(big.Int).SetInt64(cy), 4)
}

// decimalFloat converts DECIMAL (96-bit magnitude hi32:lo64, scale 0..28,
// sign bit 0x80) to the nearest float64.
func decimalFloat(scale, sign byte, hi32 uint32, lo64 uint64) float64 {
	m := new(big.Int).SetUint64(uint64(hi32))
	m.Lsh(m, 64)
	m.Or(m, new(big.Int).SetUint64(lo64))
	if sign&0x80 != 0 {
		m.Neg(m)
	}
	return decimalString(m, int(scale))
}

// decimalString divides m by 10^scale exactly (via the decimal text) and
// rounds once to float64.
func decimalString(m *big.Int, scale int) float64 {
	s := m.String()
	neg := s[0] == '-'
	if neg {
		s = s[1:]
	}
	if scale > 0 {
		for len(s) <= scale {
			s = "0" + s
		}
		s = s[:len(s)-scale] + "." + s[len(s)-scale:]
	}
	if neg {
		s = "-" + s
	}
	f, _ := strconv.ParseFloat(s, 64)
	return f
}
