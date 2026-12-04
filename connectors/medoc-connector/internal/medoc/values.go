package medoc

import (
	"bytes"
	"encoding/json"
	"fmt"
	"math"
	"strconv"
	"strings"
	"time"
)

// Kind is the COM type a JSON value is sent as.
type Kind int

const (
	KindString Kind = iota // VT_BSTR
	KindInt                // VT_I4
	KindFloat              // VT_R8
	KindBool               // VT_BOOL
	KindDate               // VT_DATE
)

// Value is a field value of a M.E.Doc blank.
type Value struct {
	Kind Kind
	S    string
	I    int32
	F    float64
	B    bool
	T    time.Time // calendar fields only; location is irrelevant
}

func (v Value) String() string {
	switch v.Kind {
	case KindString:
		return strconv.Quote(v.S)
	case KindInt:
		return "i4:" + strconv.FormatInt(int64(v.I), 10)
	case KindFloat:
		return "r8:" + strconv.FormatFloat(v.F, 'g', -1, 64)
	case KindBool:
		return "bool:" + strconv.FormatBool(v.B)
	case KindDate:
		return "date:" + v.T.Format("2006-01-02")
	}
	return "?"
}

// Field is one name/value pair of a row; rows keep the JSON key order.
type Field struct {
	Name  string
	Value Value
}

// Row is a JSON object of field values. null values are dropped.
type Row []Field

// UnmarshalJSON parses an object keeping key order.
func (r *Row) UnmarshalJSON(b []byte) error {
	dec := json.NewDecoder(bytes.NewReader(b))
	dec.UseNumber()
	tok, err := dec.Token()
	if err != nil {
		return err
	}
	if d, ok := tok.(json.Delim); !ok || d != '{' {
		return fmt.Errorf("рядок має бути об'єктом JSON")
	}
	out := Row{}
	for dec.More() {
		tok, err := dec.Token()
		if err != nil {
			return err
		}
		name, _ := tok.(string)
		var raw json.RawMessage
		if err := dec.Decode(&raw); err != nil {
			return err
		}
		v, skip, err := ParseValue(raw)
		if err != nil {
			return fmt.Errorf("поле %s: %w", name, err)
		}
		if !skip {
			out = append(out, Field{Name: name, Value: v})
		}
	}
	if _, err := dec.Token(); err != nil {
		return err
	}
	*r = out
	return nil
}

// ParseValue converts a JSON value: string, number, bool, null (skip=true) or
// {"date": "YYYY-MM-DD"}.
//
// Numbers: JavaScript does not distinguish 1 from 1.0, so a number is sent as
// VT_I4 when it is integral and fits int32, otherwise as VT_R8.
func ParseValue(raw json.RawMessage) (v Value, skip bool, err error) {
	s := bytes.TrimSpace(raw)
	if len(s) == 0 {
		return v, false, fmt.Errorf("порожнє значення")
	}
	switch s[0] {
	case 'n':
		return v, true, nil
	case 't', 'f':
		var b bool
		if err := json.Unmarshal(s, &b); err != nil {
			return v, false, err
		}
		return Value{Kind: KindBool, B: b}, false, nil
	case '"':
		var str string
		if err := json.Unmarshal(s, &str); err != nil {
			return v, false, err
		}
		return Value{Kind: KindString, S: str}, false, nil
	case '{':
		var obj map[string]json.RawMessage
		if err := json.Unmarshal(s, &obj); err != nil {
			return v, false, err
		}
		raw, ok := obj["date"]
		if !ok || len(obj) != 1 {
			return v, false, fmt.Errorf("об'єкт значення має бути {\"date\": \"РРРР-ММ-ДД\"}")
		}
		if bytes.Equal(bytes.TrimSpace(raw), []byte("null")) {
			return v, true, nil
		}
		var ds string
		if err := json.Unmarshal(raw, &ds); err != nil {
			return v, false, fmt.Errorf("дата має бути рядком РРРР-ММ-ДД")
		}
		t, err := ParseDate(ds)
		if err != nil {
			return v, false, err
		}
		return Value{Kind: KindDate, T: t}, false, nil
	case '[':
		return v, false, fmt.Errorf("масиви не підтримуються")
	}
	f, err := strconv.ParseFloat(string(s), 64)
	if err != nil || math.IsInf(f, 0) || math.IsNaN(f) {
		return v, false, fmt.Errorf("неправильне число %s", s)
	}
	if f == math.Trunc(f) && f >= math.MinInt32 && f <= math.MaxInt32 {
		return Value{Kind: KindInt, I: int32(f)}, false, nil
	}
	return Value{Kind: KindFloat, F: f}, false, nil
}

// ParseDate accepts "YYYY-MM-DD" and "YYYY-MM-DDTHH:MM:SS" (time part kept).
func ParseDate(s string) (time.Time, error) {
	s = strings.TrimSpace(s)
	for _, layout := range []string{"2006-01-02", "2006-01-02T15:04:05", "2006-01-02 15:04:05"} {
		if t, err := time.Parse(layout, s); err == nil {
			return t, nil
		}
	}
	return time.Time{}, fmt.Errorf("неправильна дата %q (очікується РРРР-ММ-ДД)", s)
}

// OADate converts calendar date/time to OLE Automation date (VT_DATE):
// days since 1899-12-30 with the time as fraction.
func OADate(t time.Time) float64 {
	u := time.Date(t.Year(), t.Month(), t.Day(), t.Hour(), t.Minute(), t.Second(), t.Nanosecond(), time.UTC)
	d := u.Sub(oaBase)
	days := math.Floor(d.Hours() / 24)
	frac := (d - time.Duration(days)*24*time.Hour).Seconds() / 86400
	if days < 0 && frac > 0 {
		// OLE dates before the base keep the time as a positive fraction of a negative day.
		return days - frac
	}
	return days + frac
}

// oaBase is day 0 of OLE Automation dates.
var oaBase = time.Date(1899, 12, 30, 0, 0, 0, 0, time.UTC)

// FromOADate converts an OLE Automation date (VT_DATE) to calendar time in
// UTC, rounded to the second. Days before the base keep the time of day as a
// positive fraction of a negative day.
func FromOADate(f float64) (time.Time, bool) {
	// VT_DATE covers years 100..9999.
	if math.IsNaN(f) || math.IsInf(f, 0) || f < -657435 || f >= 2958466 {
		return time.Time{}, false
	}
	days := math.Trunc(f)
	frac := math.Abs(f - days)
	secs := math.Round(frac * 86400)
	return oaBase.AddDate(0, 0, int(days)).Add(time.Duration(secs) * time.Second), true
}

// FormatDateTime is the JSON form of a date read from M.E.Doc: "YYYY-MM-DD"
// at midnight, otherwise "YYYY-MM-DDTHH:MM:SS".
func FormatDateTime(t time.Time) string {
	if t.Hour() == 0 && t.Minute() == 0 && t.Second() == 0 {
		return t.Format("2006-01-02")
	}
	return t.Format("2006-01-02T15:04:05")
}

// OADateJSON converts VT_DATE to its JSON value (string, nil when out of range).
func OADateJSON(f float64) any {
	t, ok := FromOADate(f)
	if !ok {
		return nil
	}
	return FormatDateTime(t)
}

// RecField is one field value read from M.E.Doc. Value is nil, string,
// int64, float64 or bool (dates are already strings).
type RecField struct {
	Name  string
	Value any
}

// Record is one record of a data set; it is a JSON object in field order.
type Record []RecField

// Get returns the value of the first field with that name (case-insensitive).
func (r Record) Get(name string) (any, bool) {
	for _, f := range r {
		if strings.EqualFold(f.Name, name) {
			return f.Value, true
		}
	}
	return nil, false
}

// MarshalJSON writes {name: value, …} keeping the field order. NaN and ±Inf
// (impossible in JSON) become null.
func (r Record) MarshalJSON() ([]byte, error) {
	var b bytes.Buffer
	b.WriteByte('{')
	for i, f := range r {
		if i > 0 {
			b.WriteByte(',')
		}
		if err := writeJSON(&b, f.Name); err != nil {
			return nil, err
		}
		b.WriteByte(':')
		v := f.Value
		if x, ok := v.(float64); ok && (math.IsNaN(x) || math.IsInf(x, 0)) {
			v = nil
		}
		if err := writeJSON(&b, v); err != nil {
			return nil, err
		}
	}
	b.WriteByte('}')
	return b.Bytes(), nil
}

func writeJSON(b *bytes.Buffer, v any) error {
	var tmp bytes.Buffer
	enc := json.NewEncoder(&tmp)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(v); err != nil {
		return err
	}
	b.Write(bytes.TrimRight(tmp.Bytes(), "\n"))
	return nil
}
