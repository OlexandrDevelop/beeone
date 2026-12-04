package mg_test

import (
	"context"
	"errors"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"beeone_app/agent/emulator"
	"beeone_app/agent/mg"
)

func TestDigestAgainstEmulator(t *testing.T) {
	srv := httptest.NewServer(emulator.New(emulator.Options{Serial: "MG1", Operators: map[int]string{1: "", 2: "pw"}}))
	defer srv.Close()
	addr := strings.TrimPrefix(srv.URL, "http://")
	ctx := context.Background()
	st, err := mg.New(addr, mg.Credentials{Operator: 1}, time.Second).GetState(ctx)
	if err != nil || st.Serial() != "MG1" || !st.Printable() {
		t.Fatalf("state %v %v", st, err)
	}
	c := mg.New(addr, mg.Credentials{Operator: 2, Password: "bad"}, time.Second)
	if _, err := c.GetState(ctx); !errors.Is(err, mg.ErrUnauthorized) || c.Realm() != "HTROM" {
		t.Fatalf("want unauthorized, got %v", err)
	}
	c = mg.New(addr, mg.Credentials{Operator: 2, Password: "pw"}, time.Second)
	for i := 0; i < 3; i++ { // the challenge is reused with a growing nc
		if _, err := c.GetState(ctx); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := c.Table(ctx, "Tax"); err != nil {
		t.Fatal(err)
	}
}

func TestErrorsAndMessages(t *testing.T) {
	for _, body := range []string{`{"err":"x25"}`, `{"err":{"e":"x25","f":2}}`, `{"err":[{"e":"x25"},{"e":"x8B"}]}`} {
		de := mg.DeviceErr([]byte(body))
		if de == nil || mg.Message(de.Codes) != mg.MsgPaper {
			t.Fatalf("%s: %v", body, de)
		}
	}
	if mg.DeviceErr([]byte(`{"err":[]}`)) != nil {
		t.Fatal("empty err is not an error")
	}
	if mg.Message([]string{"xD3"}) != mg.MsgShift24 || !strings.Contains(mg.Message([]string{"x99"}), "x99") {
		t.Fatal("messages")
	}
	if mg.DrawerProcedure([]string{"printreport", "opendrawer"}) != "opendrawer" {
		t.Fatal("drawer")
	}
}
