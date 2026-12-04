package core

import "testing"

func TestNewer(t *testing.T) {
	for _, c := range []struct {
		a, b string
		want bool
	}{{"0.0.2", "0.0.1", true}, {"0.1", "0.0.9", true}, {"1.0.0", "1.0", false}, {"0.0.1", "0.0.1", false}, {"0.0.9", "0.0.10", false}} {
		if Newer(c.a, c.b) != c.want {
			t.Fatal(c)
		}
	}
}

func TestTapeMatch(t *testing.T) {
	tape := []map[string]any{
		{"F": []any{map[string]any{"C": map[string]any{"cm": "BeeOne: A"}}}, "no": 1.0},
		{"F": []any{map[string]any{"C": map[string]any{"cm": "BeeOne: B"}}}, "no": 2.0},
	}
	if tapeMatch(tape, "BeeOne: B") == nil || tapeMatch(tape, "BeeOne: A") != nil {
		t.Fatal("only the last receipt counts")
	}
}
