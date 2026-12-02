package medoc

import (
	"bytes"
	"encoding/json"
	"math"
	"testing"
	"time"
	"unicode/utf8"
)

func TestFromOADate(t *testing.T) {
	cases := []struct {
		in   float64
		want any
	}{
		{0, "1899-12-30"},
		{1, "1899-12-31"},
		{46357, "2026-12-01"},
		{46357.25, "2026-12-01T06:00:00"},
		{46357.99999999, "2026-12-02"},         // rounds to the next midnight
		{46357.0000058, "2026-12-01T00:00:01"}, // 0.5 s → 1 s
		{-1.25, "1899-12-29T06:00:00"},         // negative day, positive time fraction
		{2958465.5, "9999-12-31T12:00:00"},     // last VT_DATE day
		{-657434, "0100-01-01"},
		{math.NaN(), nil},
		{math.Inf(1), nil},
		{3e6, nil},
	}
	for _, c := range cases {
		if got := OADateJSON(c.in); got != c.want {
			t.Errorf("%v: got %v, want %v", c.in, got, c.want)
		}
	}
	// Round trip with the writer.
	for _, s := range []string{"2026-07-15", "2026-07-15T23:59:59", "1999-01-01T00:00:01"} {
		tm, _ := ParseDate(s)
		if got := OADateJSON(OADate(tm)); got != s {
			t.Errorf("round trip %s → %v", s, got)
		}
	}
	if tm, ok := FromOADate(46357); !ok || !tm.Equal(time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC)) {
		t.Errorf("%v", tm)
	}
}

func TestRecordJSON(t *testing.T) {
	r := Record{{"Б", "<a&b>"}, {"N", int64(5)}, {"F", math.NaN()}, {"X", nil}, {"T", true}, {"R", 0.1}}
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf) // as the server writes answers
	enc.SetEscapeHTML(false)
	err := enc.Encode(r)
	if b := buf.String(); err != nil || b != `{"Б":"<a&b>","N":5,"F":null,"X":null,"T":true,"R":0.1}`+"\n" {
		t.Errorf("%s %v", b, err)
	}
	if b, _ := json.Marshal(Record{}); string(b) != `{}` {
		t.Errorf("%s", b)
	}
	if v, ok := r.Get("n"); !ok || v != int64(5) {
		t.Errorf("Get %v %v", v, ok)
	}
}

func TestAttachmentNames(t *testing.T) {
	for in, want := range map[string]string{
		"Акт.pdf":        "Акт.pdf",
		`a/b\c:d*e?.pdf`: "a_b_c_d_e_.pdf",
		" x.pdf. ":       "x.pdf",
		"tab\there.txt":  "tab_here.txt",
		"CON.txt":        "_CON.txt",
		"":               "_",
		"...":            "_",
	} {
		if got := SafeFileName(in); got != want {
			t.Errorf("SafeFileName(%q) = %q, want %q", in, got, want)
		}
	}
	long := "Рахунок-фактура постачальника за листопад 2026 року №12345.pdf"
	s := ShortenName(long, 50)
	if utf8.RuneCountInString(s) > 50 || s[len(s)-4:] != ".pdf" {
		t.Errorf("%q", s)
	}
	if s := ShortenName("x."+string(make([]rune, 0))+"averyveryveryveryveryverylongextension", 20); utf8.RuneCountInString(s) != 20 {
		t.Errorf("long extension %q", s)
	}
	if s := ShortenName("short.pdf", 50); s != "short.pdf" {
		t.Errorf("%q", s)
	}
	got := attachFileNames([]string{"a.pdf", "A.PDF", "a.pdf", long, long})
	want := []string{"a.pdf", "A (2).PDF", "a (3).pdf", ShortenName(long, 50), ""}
	for i := 0; i < 4; i++ {
		if got[i] != want[i] {
			t.Errorf("%d: %q, want %q", i, got[i], want[i])
		}
	}
	if utf8.RuneCountInString(got[4]) > 50 || got[4] == got[3] || got[4][len(got[4])-8:] != " (2).pdf" {
		t.Errorf("dup long: %q", got[4])
	}
}
