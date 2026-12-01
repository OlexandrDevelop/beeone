package medoc

import (
	"encoding/json"
	"math"
	"testing"
	"time"
)

func TestParseValue(t *testing.T) {
	cases := []struct {
		in   string
		want Value
		skip bool
		bad  bool
	}{
		{`"abc"`, Value{Kind: KindString, S: "abc"}, false, false},
		{`""`, Value{Kind: KindString}, false, false},
		{`1`, Value{Kind: KindInt, I: 1}, false, false},
		{`-7`, Value{Kind: KindInt, I: -7}, false, false},
		{`1200.0`, Value{Kind: KindInt, I: 1200}, false, false},
		{`200.5`, Value{Kind: KindFloat, F: 200.5}, false, false},
		{`0.1`, Value{Kind: KindFloat, F: 0.1}, false, false},
		{`2147483647`, Value{Kind: KindInt, I: math.MaxInt32}, false, false},
		{`2147483648`, Value{Kind: KindFloat, F: 2147483648}, false, false},
		{`-2147483649`, Value{Kind: KindFloat, F: -2147483649}, false, false},
		{`1e3`, Value{Kind: KindInt, I: 1000}, false, false},
		{`true`, Value{Kind: KindBool, B: true}, false, false},
		{`false`, Value{Kind: KindBool}, false, false},
		{`null`, Value{}, true, false},
		{`{"date":"2026-07-15"}`, Value{Kind: KindDate, T: time.Date(2026, 7, 15, 0, 0, 0, 0, time.UTC)}, false, false},
		{`{"date":null}`, Value{}, true, false},
		{`{"date":"15.07.2026"}`, Value{}, false, true},
		{`{"x":1}`, Value{}, false, true},
		{`[1]`, Value{}, false, true},
		{`1e999`, Value{}, false, true},
	}
	for _, c := range cases {
		v, skip, err := ParseValue(json.RawMessage(c.in))
		if (err != nil) != c.bad {
			t.Errorf("%s: err=%v", c.in, err)
			continue
		}
		if c.bad {
			continue
		}
		if skip != c.skip || v != c.want {
			t.Errorf("%s: got %+v skip=%v, want %+v skip=%v", c.in, v, skip, c.want, c.skip)
		}
	}
}

func TestRowKeepsOrder(t *testing.T) {
	var r Row
	if err := json.Unmarshal([]byte(`{"Z":1,"A":"x","M":null,"B":{"date":"2026-01-02"}}`), &r); err != nil {
		t.Fatal(err)
	}
	if len(r) != 3 || r[0].Name != "Z" || r[1].Name != "A" || r[2].Name != "B" {
		t.Errorf("%+v", r)
	}
	if err := json.Unmarshal([]byte(`[1]`), &r); err == nil {
		t.Error("array row accepted")
	}
	if err := json.Unmarshal([]byte(`{"A":[1]}`), &r); err == nil {
		t.Error("array value accepted")
	}
}

func TestOADate(t *testing.T) {
	for _, c := range []struct {
		t    time.Time
		want float64
	}{
		{time.Date(1899, 12, 30, 0, 0, 0, 0, time.UTC), 0},
		{time.Date(1900, 1, 1, 0, 0, 0, 0, time.UTC), 2},
		{time.Date(2000, 1, 1, 0, 0, 0, 0, time.UTC), 36526},
		{time.Date(2026, 7, 1, 0, 0, 0, 0, time.UTC), 46204},
		{time.Date(2026, 7, 1, 12, 0, 0, 0, time.FixedZone("EET", 3*3600)), 46204.5},
	} {
		if got := OADate(c.t); math.Abs(got-c.want) > 1e-9 {
			t.Errorf("%v: %v want %v", c.t, got, c.want)
		}
	}
}
