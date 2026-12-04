//go:build windows

// Package comole is the real M.E.Doc backend: late-bound IDispatch calls on
// MEDOC.ZApplication via go-ole.
//
// IDispatch::Invoke is called directly (not via go-ole's Invoke) because
// go-ole converts time.Time to a BSTR and *VARIANT to VT_VARIANT|VT_BYREF;
// M.E.Doc needs by-value VT_DATE and VT_ERROR(DISP_E_PARAMNOTFOUND).
package comole

import (
	"fmt"
	"math"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"unsafe"

	ole "github.com/go-ole/go-ole"
	"golang.org/x/sys/windows"

	"beeone_app/medoc-connector/internal/medoc"
)

const (
	hrDispException   = 0x80020009
	hrParamNotFound   = 0x80020004
	hrUnknownName     = 0x80020006
	hrMemberNotFound  = 0x80020003
	hrClassNotReg     = 0x80040154
	hrInvalidClassStr = 0x800401F3
	hrSFalse          = 0x00000001
	hrChangedMode     = 0x80010106 // RPC_E_CHANGED_MODE

	flagGet = ole.DISPATCH_METHOD | ole.DISPATCH_PROPERTYGET // VB-style late binding
	flagPut = ole.DISPATCH_PROPERTYPUT
)

// dispParams mirrors DISPPARAMS.
type dispParams struct {
	rgvarg            uintptr
	rgdispidNamedArgs uintptr
	cArgs             uint32
	cNamedArgs        uint32
}

// excepInfo mirrors EXCEPINFO.
type excepInfo struct {
	wCode             uint16
	wReserved         uint16
	bstrSource        *uint16
	bstrDescription   *uint16
	bstrHelpFile      *uint16
	dwHelpContext     uint32
	pvReserved        uintptr
	pfnDeferredFillIn uintptr
	scode             uint32
}

// COMError is an exception or failed HRESULT from M.E.Doc.
type COMError struct {
	Op          string
	HR          uint32
	SCode       uint32
	Source      string
	Description string
}

// Error returns M.E.Doc's own text when there is one (shown to the user).
func (e *COMError) Error() string {
	if d := strings.TrimSpace(e.Description); d != "" {
		return d
	}
	code := e.HR
	if e.HR == hrDispException && e.SCode != 0 {
		code = e.SCode
	}
	return fmt.Sprintf("%s: %s (0x%08X)", e.Op, strings.TrimSpace(ole.NewError(uintptr(code)).Error()), code)
}

// Detail is the log form.
func (e *COMError) Detail() string {
	return fmt.Sprintf("%s: hr=0x%08X scode=0x%08X source=%q description=%q", e.Op, e.HR, e.SCode, e.Source, e.Description)
}

// --- argument VARIANTs (by value) ---

type arg = ole.VARIANT

func aStr(s string) arg {
	return ole.NewVariant(ole.VT_BSTR, int64(uintptr(unsafe.Pointer(ole.SysAllocStringLen(s)))))
}
func aI4(i int32) arg { return ole.NewVariant(ole.VT_I4, int64(i)) }
func aR8(f float64) arg {
	return ole.NewVariant(ole.VT_R8, int64(math.Float64bits(f)))
}
func aBool(b bool) arg {
	if b {
		return ole.NewVariant(ole.VT_BOOL, 0xFFFF) // VARIANT_TRUE
	}
	return ole.NewVariant(ole.VT_BOOL, 0)
}
func aDate(oa float64) arg { return ole.NewVariant(ole.VT_DATE, int64(math.Float64bits(oa))) }

// aMissing is an omitted optional parameter.
func aMissing() arg { return ole.NewVariant(ole.VT_ERROR, int64(uint32(hrParamNotFound))) }

func aValue(v medoc.Value) arg {
	switch v.Kind {
	case medoc.KindInt:
		return aI4(v.I)
	case medoc.KindFloat:
		return aR8(v.F)
	case medoc.KindBool:
		return aBool(v.B)
	case medoc.KindDate:
		return aDate(medoc.OADate(v.T))
	}
	return aStr(v.S)
}

// invoke calls IDispatch::Invoke by name. Arguments are given in call order
// and are freed (VariantClear) afterwards. The caller owns the result
// VARIANT and must VariantClear it (or keep the IDispatch inside).
func invoke(d *ole.IDispatch, op, name string, flags uint16, args ...arg) (*ole.VARIANT, error) {
	defer func() {
		for i := range args {
			_ = ole.VariantClear(&args[i])
		}
	}()
	dispid, err := d.GetSingleIDOfName(name)
	if err != nil {
		hr := uint32(0)
		if oe, ok := err.(*ole.OleError); ok {
			hr = uint32(oe.Code())
		}
		return nil, &COMError{Op: op, HR: hr, Description: ""}
	}

	// DISPPARAMS wants arguments in reverse order.
	rev := make([]ole.VARIANT, len(args))
	for i := range args {
		rev[len(args)-1-i] = args[i]
	}
	var dp dispParams
	if len(rev) > 0 {
		dp.rgvarg = uintptr(unsafe.Pointer(&rev[0]))
		dp.cArgs = uint32(len(rev))
	}
	named := [1]int32{ole.DISPID_PROPERTYPUT}
	if flags&ole.DISPATCH_PROPERTYPUT != 0 {
		dp.rgdispidNamedArgs = uintptr(unsafe.Pointer(&named[0]))
		dp.cNamedArgs = 1
	}

	res := new(ole.VARIANT)
	ole.VariantInit(res)
	var ei excepInfo
	var argErr uint32
	hr, _, _ := syscall.SyscallN(d.VTable().Invoke,
		uintptr(unsafe.Pointer(d)),
		uintptr(dispid),
		uintptr(unsafe.Pointer(ole.IID_NULL)),
		uintptr(ole.GetUserDefaultLCID()),
		uintptr(flags),
		uintptr(unsafe.Pointer(&dp)),
		uintptr(unsafe.Pointer(res)),
		uintptr(unsafe.Pointer(&ei)),
		uintptr(unsafe.Pointer(&argErr)))
	runtime.KeepAlive(rev)
	runtime.KeepAlive(named)
	if uint32(hr) != 0 {
		ce := &COMError{Op: op, HR: uint32(hr)}
		if uint32(hr) == hrDispException {
			if ei.pfnDeferredFillIn != 0 {
				syscall.SyscallN(ei.pfnDeferredFillIn, uintptr(unsafe.Pointer(&ei)))
			}
			ce.SCode = ei.scode
			if ei.bstrDescription != nil {
				ce.Description = ole.BstrToString(ei.bstrDescription)
			}
			if ei.bstrSource != nil {
				ce.Source = ole.BstrToString(ei.bstrSource)
			}
			for _, b := range []*uint16{ei.bstrSource, ei.bstrDescription, ei.bstrHelpFile} {
				if b != nil {
					ole.SysFreeString((*int16)(unsafe.Pointer(b)))
				}
			}
		}
		_ = ole.VariantClear(res)
		return nil, ce
	}
	return res, nil
}

// call invokes and discards the result.
func call(d *ole.IDispatch, op, name string, flags uint16, args ...arg) error {
	res, err := invoke(d, op, name, flags, args...)
	if err != nil {
		return err
	}
	_ = ole.VariantClear(res)
	return nil
}

// callObj invokes and returns the IDispatch result (caller releases).
func callObj(d *ole.IDispatch, op, name string, args ...arg) (*ole.IDispatch, error) {
	res, err := invoke(d, op, name, flagGet, args...)
	if err != nil {
		return nil, err
	}
	switch res.VT {
	case ole.VT_DISPATCH:
		disp := res.ToIDispatch()
		if disp == nil {
			return nil, &COMError{Op: op, Description: op + ": M.E.Doc повернув порожній об'єкт"}
		}
		return disp, nil // reference moves to the caller
	case ole.VT_UNKNOWN:
		unk := res.ToIUnknown()
		if unk == nil {
			return nil, &COMError{Op: op, Description: op + ": M.E.Doc повернув порожній об'єкт"}
		}
		disp, err := unk.QueryInterface(ole.IID_IDispatch)
		unk.Release()
		if err != nil {
			return nil, &COMError{Op: op, Description: op + ": об'єкт без IDispatch"}
		}
		return disp, nil
	}
	vt := res.VT
	_ = ole.VariantClear(res)
	return nil, &COMError{Op: op, Description: fmt.Sprintf("%s: очікувався об'єкт, отримано VT=%d", op, vt)}
}

// callString invokes and converts the result to text.
func callString(d *ole.IDispatch, op, name string, args ...arg) (string, error) {
	res, err := invoke(d, op, name, flagGet, args...)
	if err != nil {
		return "", err
	}
	defer ole.VariantClear(res)
	switch res.VT {
	case ole.VT_EMPTY, ole.VT_NULL:
		return "", nil
	case ole.VT_BSTR:
		return res.ToString(), nil
	}
	if n, ok := variantInt(res); ok {
		return strconv.FormatInt(n, 10), nil
	}
	return fmt.Sprint(res.Value()), nil
}

// callInt invokes and converts the result to int.
func callInt(d *ole.IDispatch, op, name string, args ...arg) (int, error) {
	res, err := invoke(d, op, name, flagGet, args...)
	if err != nil {
		return 0, err
	}
	defer ole.VariantClear(res)
	if n, ok := variantInt(res); ok {
		return int(n), nil
	}
	if res.VT == ole.VT_BSTR {
		if n, err := strconv.Atoi(strings.TrimSpace(res.ToString())); err == nil {
			return n, nil
		}
	}
	if res.VT == ole.VT_EMPTY || res.VT == ole.VT_NULL {
		return 0, nil
	}
	return 0, &COMError{Op: op, Description: fmt.Sprintf("%s: очікувалося число, отримано VT=%d", op, res.VT)}
}

// callBool invokes and converts the result to bool (VT_BOOL, numbers, "True").
func callBool(d *ole.IDispatch, op, name string, args ...arg) (bool, error) {
	res, err := invoke(d, op, name, flagGet, args...)
	if err != nil {
		return false, err
	}
	defer ole.VariantClear(res)
	if n, ok := variantInt(res); ok {
		return n != 0, nil
	}
	if res.VT == ole.VT_BSTR {
		if b, err := strconv.ParseBool(strings.TrimSpace(res.ToString())); err == nil {
			return b, nil
		}
	}
	return false, &COMError{Op: op, Description: fmt.Sprintf("%s: очікувалося так/ні, отримано VT=%d", op, res.VT)}
}

var procVariantChangeType = windows.NewLazySystemDLL("oleaut32.dll").NewProc("VariantChangeType")

// variantValue converts a result VARIANT to a JSON value (see variantJSON).
// By-reference VARIANTs are followed; other types the converter does not
// know (by-reference scalars, …) go through VariantChangeType(VT_BSTR);
// objects, arrays and failures give nil. v is not cleared.
func variantValue(v *ole.VARIANT) any {
	return variantValueDepth(v, 0)
}

func variantValueDepth(v *ole.VARIANT, depth int) any {
	rawp := (*[16]byte)(unsafe.Pointer(v))
	if out, ok := variantJSON(*rawp, v.ToString); ok {
		return out
	}
	vt := uint16(v.VT)
	switch {
	case vt == vtByRef|vtVariant:
		inner := *(**ole.VARIANT)(unsafe.Pointer(&v.Val))
		if inner == nil || depth > 2 {
			return nil
		}
		return variantValueDepth(inner, depth+1)
	case vt&vtArray != 0, vt == vtDispatch, vt == vtUnknown:
		return nil
	}
	conv := new(ole.VARIANT)
	ole.VariantInit(conv)
	defer ole.VariantClear(conv)
	hr, _, _ := procVariantChangeType.Call(uintptr(unsafe.Pointer(conv)), uintptr(unsafe.Pointer(v)), 0, uintptr(ole.VT_BSTR))
	if hr != 0 || conv.VT != ole.VT_BSTR {
		return nil
	}
	return conv.ToString()
}

func variantInt(v *ole.VARIANT) (int64, bool) {
	u := uint64(v.Val)
	switch v.VT {
	case ole.VT_I1:
		return int64(int8(u)), true
	case ole.VT_UI1:
		return int64(uint8(u)), true
	case ole.VT_I2:
		return int64(int16(u)), true
	case ole.VT_UI2:
		return int64(uint16(u)), true
	case ole.VT_I4, ole.VT_INT:
		return int64(int32(u)), true
	case ole.VT_UI4, ole.VT_UINT:
		return int64(uint32(u)), true
	case ole.VT_I8:
		return int64(u), true
	case ole.VT_UI8:
		return int64(u), true
	case ole.VT_BOOL:
		if uint16(u) != 0 {
			return 1, true
		}
		return 0, true
	case ole.VT_R4:
		return int64(math.Float32frombits(uint32(u))), true
	case ole.VT_R8:
		return int64(math.Float64frombits(u)), true
	}
	return 0, false
}
