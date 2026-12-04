package server

import (
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"beeone_app/medoc-connector/internal/medoc"
	"beeone_app/medoc-connector/internal/medoctest"
	"beeone_app/medoc-connector/internal/sta"
)

const site = "https://firm.example.com"

type env struct {
	srv   *Server
	h     http.Handler
	fake  *medoctest.Fake
	cfg   *Config
	asked atomic.Int32
	dir   string
}

func newEnv(t *testing.T, answer bool) *env {
	t.Helper()
	e := &env{fake: medoctest.New(), dir: t.TempDir()}
	cfg, err := LoadConfig(filepath.Join(e.dir, "config.json"))
	if err != nil {
		t.Fatal(err)
	}
	e.cfg = cfg
	e.srv = &Server{
		Version: "1.0.0",
		Guard: &Guard{Config: cfg, Timeout: 2 * time.Second, Ask: func(o string) bool {
			e.asked.Add(1)
			time.Sleep(20 * time.Millisecond)
			return answer
		}},
		COM:      sta.Start(nil),
		NewApp:   e.fake.Factory,
		Launch:   func() error { return nil },
		InfoWait: 100 * time.Millisecond,
	}
	e.h = e.srv.Handler()
	return e
}

func (e *env) do(method, path, origin, body string) *httptest.ResponseRecorder {
	var r *http.Request
	if body != "" {
		r = httptest.NewRequest(method, "http://127.0.0.1:47321"+path, strings.NewReader(body))
		r.Header.Set("Content-Type", "application/json")
	} else {
		r = httptest.NewRequest(method, "http://127.0.0.1:47321"+path, nil)
	}
	if origin != "" {
		r.Header.Set("Origin", origin)
	}
	w := httptest.NewRecorder()
	e.h.ServeHTTP(w, r)
	return w
}

func body(t *testing.T, w *httptest.ResponseRecorder) map[string]any {
	t.Helper()
	var m map[string]any
	if err := json.Unmarshal(w.Body.Bytes(), &m); err != nil {
		t.Fatalf("json %q: %v", w.Body.String(), err)
	}
	return m
}

func TestInfoWithoutOrigin(t *testing.T) {
	e := newEnv(t, false)
	w := e.do("GET", "/v1/info", "", "")
	m := body(t, w)
	if w.Code != 200 || m["ok"] != true || m["connector"] != "1.0.0" || m["medoc"] != "11.02.999" ||
		m["edrpou"] != "12345678" || m["dept"] != "" || m["running"] != true {
		t.Fatalf("%d %v", w.Code, m)
	}
	if w.Header().Get("Access-Control-Allow-Origin") != "" {
		t.Error("CORS header without Origin")
	}
	if e.fake.Live() != 0 {
		t.Error("App not released")
	}
}

func TestInfoMedocNotInstalled(t *testing.T) {
	e := newEnv(t, false)
	e.fake.NotFound = true
	m := body(t, e.do("GET", "/v1/info", "", ""))
	if m["ok"] != true || m["running"] != false || m["medoc"] != "" || m["edrpou"] != "" {
		t.Fatalf("%v", m)
	}
}

func TestInfoBusyDuringPush(t *testing.T) {
	e := newEnv(t, false)
	// warm cache
	body(t, e.do("GET", "/v1/info", "", ""))
	release := make(chan struct{})
	started := make(chan struct{})
	go e.srv.COM.Do(func() { close(started); <-release })
	<-started
	t0 := time.Now()
	m := body(t, e.do("GET", "/v1/info", "", ""))
	close(release)
	if m["busy"] != true || m["running"] != true || m["medoc"] != "11.02.999" {
		t.Fatalf("%v", m)
	}
	if d := time.Since(t0); d > 5*time.Second {
		t.Errorf("took %s", d)
	}
}

func TestNoOriginOnlyInfo(t *testing.T) {
	e := newEnv(t, true)
	for _, c := range []struct{ m, p string }{{"POST", "/v1/push"}, {"POST", "/v1/launch"}, {"OPTIONS", "/v1/info"}, {"POST", "/v1/info"}} {
		w := e.do(c.m, c.p, "", `{}`)
		if w.Code != 403 || body(t, w)["error"] != "origin_denied" {
			t.Errorf("%s %s: %d %s", c.m, c.p, w.Code, w.Body)
		}
	}
	if e.asked.Load() != 0 {
		t.Error("dialog shown for request without Origin")
	}
}

func TestHostHeaderChecked(t *testing.T) {
	e := newEnv(t, true)
	r := httptest.NewRequest("GET", "http://evil.example:47321/v1/info", nil)
	w := httptest.NewRecorder()
	e.h.ServeHTTP(w, r)
	if w.Code != 403 {
		t.Errorf("%d", w.Code)
	}
}

func checkCORS(t *testing.T, w *httptest.ResponseRecorder, origin string) {
	t.Helper()
	h := w.Header()
	want := map[string]string{
		"Access-Control-Allow-Origin":          origin,
		"Access-Control-Allow-Methods":         "GET, POST, OPTIONS",
		"Access-Control-Allow-Headers":         "Content-Type",
		"Access-Control-Allow-Private-Network": "true",
		"Vary":                                 "Origin",
	}
	for k, v := range want {
		if h.Get(k) != v {
			t.Errorf("%s = %q, want %q", k, h.Get(k), v)
		}
	}
}

func TestPreflightAskOnceAndRemember(t *testing.T) {
	e := newEnv(t, true)
	r := httptest.NewRequest("OPTIONS", "http://127.0.0.1:47321/v1/push", nil)
	r.Header.Set("Origin", site)
	r.Header.Set("Access-Control-Request-Method", "POST")
	r.Header.Set("Access-Control-Request-Private-Network", "true")
	w := httptest.NewRecorder()
	e.h.ServeHTTP(w, r)
	if w.Code != 204 {
		t.Fatalf("%d", w.Code)
	}
	checkCORS(t, w, site)

	w = e.do("GET", "/v1/info", site, "")
	if w.Code != 200 {
		t.Fatalf("%d", w.Code)
	}
	checkCORS(t, w, site)
	if e.asked.Load() != 1 {
		t.Errorf("asked %d times", e.asked.Load())
	}
	b, _ := os.ReadFile(filepath.Join(e.dir, "config.json"))
	var c struct {
		Allowed []string `json:"allowed_origins"`
		Denied  []string `json:"denied_origins"`
		Dir     *string  `json:"medoc_dir"`
	}
	if err := json.Unmarshal(b, &c); err != nil || len(c.Allowed) != 1 || c.Allowed[0] != site || c.Dir == nil {
		t.Errorf("config: %s", b)
	}
	// reload: remembered across restarts
	cfg2, _ := LoadConfig(filepath.Join(e.dir, "config.json"))
	if cfg2.Decision("HTTPS://firm.example.com/") != 1 {
		t.Error("not remembered")
	}
}

func TestDeniedOrigin(t *testing.T) {
	e := newEnv(t, false)
	for i := 0; i < 2; i++ {
		w := e.do("POST", "/v1/push", site, `{}`)
		if w.Code != 403 || body(t, w)["error"] != "origin_denied" {
			t.Fatalf("%d %s", w.Code, w.Body)
		}
		if w.Header().Get("Access-Control-Allow-Origin") != "" {
			t.Error("ACAO for denied origin")
		}
	}
	if e.asked.Load() != 1 {
		t.Errorf("asked %d", e.asked.Load())
	}
}

func TestConcurrentRequestsShareDialog(t *testing.T) {
	e := newEnv(t, true)
	var wg sync.WaitGroup
	for i := 0; i < 8; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if w := e.do("GET", "/v1/info", site, ""); w.Code != 200 {
				t.Errorf("%d", w.Code)
			}
		}()
	}
	wg.Wait()
	if e.asked.Load() != 1 {
		t.Errorf("asked %d", e.asked.Load())
	}
}

func TestDialogsSerialized(t *testing.T) {
	var cur, peak atomic.Int32
	g := &Guard{Config: &Config{}, Timeout: 5 * time.Second, Ask: func(string) bool {
		n := cur.Add(1)
		if n > peak.Load() {
			peak.Store(n)
		}
		time.Sleep(20 * time.Millisecond)
		cur.Add(-1)
		return true
	}}
	var wg sync.WaitGroup
	for _, o := range []string{"https://a.example", "https://b.example", "https://c.example"} {
		wg.Add(1)
		go func(o string) { defer wg.Done(); g.Allowed(o) }(o)
	}
	wg.Wait()
	if peak.Load() != 1 {
		t.Errorf("parallel dialogs: %d", peak.Load())
	}
}

func TestDialogTimeout(t *testing.T) {
	block := make(chan struct{})
	defer close(block)
	g := &Guard{Config: &Config{}, Timeout: 50 * time.Millisecond, Ask: func(string) bool { <-block; return true }}
	if g.Allowed(site) {
		t.Error("allowed on timeout")
	}
}

func TestPushEndToEnd(t *testing.T) {
	e := newEnv(t, true)
	e.fake.Fields = map[string][]string{"TAB1": {"TAB1_A1"}}
	w := e.do("POST", "/v1/push", site, `{"edrpou":"12345678","dept":"","docs":[
		{"id":"D1","blank":"J1201016","period":"2026-07-01","steps":[{"dataset":"TAB1","rows":[{"TAB1_A1":1,"TAB1_A1322":"x"}]}]}],
		"send":1,"open":false}`)
	m := body(t, w)
	if w.Code != 200 || m["ok"] != true || m["sent"] != float64(1) {
		t.Fatalf("%d %s", w.Code, w.Body)
	}
	r := m["results"].([]any)[0].(map[string]any)
	if r["id"] != "D1" || r["ok"] != true || r["send_status"] != float64(0) || r["doc_status"] != float64(2) {
		t.Errorf("%v", r)
	}
	if ws := r["warnings"].([]any); len(ws) != 1 || !strings.HasPrefix(ws[0].(string), "TAB1_A1322: ") {
		t.Errorf("warnings %v", ws)
	}
	checkCORS(t, w, site)
	if e.fake.Live() != 0 {
		t.Error("COM objects leaked")
	}
}

func TestPushLicenceAndMismatch(t *testing.T) {
	e := newEnv(t, true)
	e.fake.FailOn["Doc.DisableScripts()"] = errors.New("Не підключено можливість передачі даних")
	m := body(t, e.do("POST", "/v1/push", site, `{"docs":[{"id":"D1","blank":"B","period":"2026-07-01","steps":[]}]}`))
	if m["ok"] != false || m["error"] != "licence" || m["message"] != "Не підключено можливість передачі даних" {
		t.Errorf("%v", m)
	}
	m = body(t, e.do("POST", "/v1/push", site, `{"edrpou":"1","docs":[{"id":"D1","blank":"B","period":"2026-07-01","steps":[]}]}`))
	if m["ok"] != false || m["error"] != "firm_mismatch" {
		t.Errorf("%v", m)
	}
	e.fake.NotFound = true
	m = body(t, e.do("POST", "/v1/push", site, `{"docs":[{"id":"D1","blank":"B","period":"2026-07-01","steps":[]}]}`))
	if m["ok"] != false || m["error"] != "medoc_not_found" {
		t.Errorf("%v", m)
	}
}

func TestBadRequests(t *testing.T) {
	e := newEnv(t, true)
	for _, b := range []string{`{`, `{"docs":[]}`, `{"docs":[{"id":"x","blank":"B","period":"2026-07-01","steps":[{"dataset":"","rows":[{"A":[1]}]}]}]}`} {
		w := e.do("POST", "/v1/push", site, b)
		if w.Code != 400 || body(t, w)["error"] != "bad_request" {
			t.Errorf("%s: %d %s", b, w.Code, w.Body)
		}
	}
	big := `{"docs":[{"id":"x","blank":"` + strings.Repeat("a", MaxBody) + `"}]}`
	w := e.do("POST", "/v1/push", site, big)
	if w.Code != 400 || !strings.Contains(body(t, w)["message"].(string), "100 МБ") {
		t.Errorf("big: %d %s", w.Code, w.Body.String()[:100])
	}
	if w := e.do("GET", "/v1/push", site, ""); w.Code != 405 {
		t.Errorf("GET push: %d", w.Code)
	}
	if w := e.do("GET", "/v1/nope", site, ""); w.Code != 404 {
		t.Errorf("nope: %d", w.Code)
	}
}

func TestStatusShowFieldsLaunch(t *testing.T) {
	e := newEnv(t, true)
	e.fake.SendStatus, e.fake.DocStatus = 9, 6
	e.fake.FailOn["App.GetSendSTTByExDocID(B)"] = errors.New("нема")
	w := e.do("POST", "/v1/status", site, `{"ids":["A","B"]}`)
	if got := strings.TrimSpace(w.Body.String()); got != `{"ok":true,"statuses":{"A":{"send_status":9,"doc_status":6},"B":null}}` {
		t.Errorf("status: %s", got)
	}
	e.fake.Reset()
	m := body(t, e.do("POST", "/v1/show", site, `{"id":"A"}`))
	if m["ok"] != true || !hasCall(e.fake.Log(), "App.ShowDocument(A)") {
		t.Errorf("show %v %v", m, e.fake.Log())
	}
	if m := body(t, e.do("POST", "/v1/show", site, `{}`)); m["error"] != "bad_request" {
		t.Errorf("show without id %v", m)
	}
	e.fake.Fields = map[string][]string{"": {"N11"}}
	m = body(t, e.do("POST", "/v1/fields", site, `{"blank":"J1201016","period":"2026-07-01","datasets":[""]}`))
	if m["ok"] != true || m["fields"].(map[string]any)[""].([]any)[0] != "N11" {
		t.Errorf("fields %v", m)
	}
	if m := body(t, e.do("POST", "/v1/launch", site, ``)); m["ok"] != true {
		t.Errorf("launch %v", m)
	}
	e.srv.Launch = func() error { return medoc.Errf(medoc.CodeNotFound, "Не знайдено ezvit.exe") }
	if m := body(t, e.do("POST", "/v1/launch", site, ``)); m["error"] != "medoc_not_found" {
		t.Errorf("launch %v", m)
	}
	if e.fake.Live() != 0 {
		t.Error("leak")
	}
}

func TestProbeInfo(t *testing.T) {
	e := newEnv(t, false)
	ts := httptest.NewServer(e.h)
	defer ts.Close()
	v, ok := ProbeInfo(strings.TrimPrefix(ts.URL, "http://"), time.Second)
	if !ok || v != "1.0.0" {
		t.Errorf("%q %v", v, ok)
	}
	other := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.Write([]byte(`{"ok":true}`)) }))
	defer other.Close()
	if _, ok := ProbeInfo(strings.TrimPrefix(other.URL, "http://"), time.Second); ok {
		t.Error("foreign server recognised as connector")
	}
}

func hasCall(list []string, s string) bool {
	for _, x := range list {
		if x == s {
			return true
		}
	}
	return false
}

func TestV11InfoCalibrateTemplate(t *testing.T) {
	e := newEnv(t, true)
	m := body(t, e.do("GET", "/v1/info", "", ""))
	if f, _ := m["features"].([]any); len(f) != 8 || f[0] != "primary" || f[4] != "template" {
		t.Errorf("features %v", m)
	}

	e.fake.Fields = map[string][]string{"": {"N11"}}
	medoc.NewCalID = func(blank string) string { return "HFCAL-" + blank + "-T" }
	w := e.do("POST", "/v1/calibrate", site, `{"blank":"J0200126","period":"2026-09-01","period_type":0,"kind":"report"}`)
	m = body(t, w)
	if w.Code != 200 || m["ok"] != true || m["blank"] != "J0200126" || m["xml"] != e.fake.SignXML {
		t.Fatalf("%d %s", w.Code, w.Body)
	}
	f := m["fields"].([]any)[0].(map[string]any)
	if f["dataset"] != "" || f["name"] != "N11" || f["marker"] != "900001" || f["kind"] != "number" || f["row"] != float64(1) {
		t.Errorf("field %v", f)
	}
	if s, ok := m["skipped"].([]any); !ok || len(s) != 0 {
		t.Errorf("skipped %v", m["skipped"])
	}
	if !hasCall(e.fake.Log(), "App.MoveToTrash(HFCAL-J0200126-T)") {
		t.Errorf("no trash: %v", e.fake.Log())
	}
	if w := e.do("POST", "/v1/calibrate", site, `{"blank":"B","period":"2026-09-01","kind":"x"}`); w.Code != 400 {
		t.Errorf("bad kind: %d %s", w.Code, w.Body)
	}

	m = body(t, e.do("POST", "/v1/template", site, `{"blank":"1С82ВН"}`))
	if m["ok"] != true || m["xml"] != "<TEMPLATE/>" || !hasCall(e.fake.Log(), "PD.GetTemplate(7,1С82ВН)") {
		t.Errorf("template %v", m)
	}
	e.fake.FailOn["PD.GetTemplate(7,НЕМА)"] = errors.New("Бланк НЕМА не знайдено")
	m = body(t, e.do("POST", "/v1/template", site, `{"blank":"НЕМА"}`))
	if m["ok"] != false || m["error"] != "medoc_error" || m["message"] != "Бланк НЕМА не знайдено" {
		t.Errorf("template error %v", m)
	}
	if e.fake.Live() != 0 {
		t.Error("leak")
	}
}

func TestV12IncomingRead(t *testing.T) {
	e := newEnv(t, true)
	m := body(t, e.do("GET", "/v1/info", "", ""))
	if f, _ := m["features"].([]any); len(f) != 8 || f[5] != "incoming" || f[6] != "read" || f[7] != "attachments" {
		t.Errorf("features %v", m)
	}

	e.fake.Rows = map[string][]medoc.Record{medoctest.ReestrName: {
		{{Name: "CardCode", Value: int64(7)}, {Name: "Doc_Date", Value: "2026-11-03"}},
	}}
	w := e.do("POST", "/v1/incoming", site, `{"date_from":"2026-11-01","date_to":"2026-11-30","doc_type":-1,"move":-1}`)
	if w.Code != 200 || strings.TrimSpace(w.Body.String()) != `{"ok":true,"rows":[{"CardCode":7,"Doc_Date":"2026-11-03"}],"truncated":false}` {
		t.Errorf("incoming %d %s", w.Code, w.Body)
	}
	if w := e.do("POST", "/v1/incoming", site, `{"date_from":"x","date_to":"2026-11-30"}`); w.Code != 400 {
		t.Errorf("bad incoming %d", w.Code)
	}

	e.fake.Fields = map[string][]string{"": {"NUM"}}
	e.fake.Rows = map[string][]medoc.Record{"": {{{Name: "NUM", Value: "15"}}}}
	e.fake.CharCode = "1С82ВН"
	w = e.do("POST", "/v1/read", site, `{"card_code":7}`)
	if w.Code != 200 || strings.TrimSpace(w.Body.String()) != `{"ok":true,"char_code":"1С82ВН","main":{"NUM":"15"},"tables":{},"xml":"PERFQ0xBUj4="}` {
		t.Errorf("read %d %s", w.Code, w.Body)
	}
	if w := e.do("POST", "/v1/read", site, `{}`); w.Code != 400 || body(t, w)["error"] != "bad_request" {
		t.Errorf("bad read %d %s", w.Code, w.Body)
	}
	e.fake.FailOn["App.OpenDocumentByExDocID(nope)"] = errors.New("Документ не знайдено")
	m = body(t, e.do("POST", "/v1/read", site, `{"id":"nope"}`))
	if m["ok"] != false || m["error"] != "medoc_error" || m["message"] != "Документ не знайдено" {
		t.Errorf("read error %v", m)
	}
	if e.fake.Live() != 0 {
		t.Error("leak")
	}
}
