// Package server is the HTTP side of HiveFirm Конектор (protocol v1.2).
package server

import (
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net"
	"net/http"
	"strings"
	"sync"
	"time"

	"beeone_app/medoc-connector/internal/medoc"
	"beeone_app/medoc-connector/internal/sta"
)

// Port and address the connector listens on.
const (
	Port         = 47321
	Addr         = "127.0.0.1:47321"
	MaxBody      = 100 << 20 // attachments: up to 20 MB per document, as BASE64
	infoBusyWait = 3 * time.Second
)

// Features is "features" of /v1/info (protocol v1.2).
var Features = []string{"primary", "packet", "period_type", "calibrate", "template", "incoming", "read", "attachments"}

// Runner executes a function on the COM (STA) thread.
type Runner interface {
	Do(fn func()) error
	TryDo(fn func(), wait time.Duration) error
}

// Server implements the connector endpoints.
type Server struct {
	Version string
	Guard   *Guard
	COM     Runner
	NewApp  medoc.Factory
	// Launch starts ezvit.exe; returns *medoc.Error on failure.
	Launch func() error
	Log    *log.Logger
	// InfoWait: how long /v1/info waits for a busy COM thread (default 3 s).
	InfoWait time.Duration

	infoMu   sync.Mutex
	lastInfo infoResp
}

type infoResp struct {
	OK        bool     `json:"ok"`
	Connector string   `json:"connector"`
	Medoc     string   `json:"medoc"`
	Edrpou    string   `json:"edrpou"`
	Dept      string   `json:"dept"`
	Running   bool     `json:"running"`
	Busy      bool     `json:"busy,omitempty"`
	Features  []string `json:"features"`
}

func (s *Server) logf(format string, a ...any) {
	if s.Log == nil {
		return
	}
	for i, v := range a {
		if err, ok := v.(error); ok {
			var d interface{ Detail() string }
			if errors.As(err, &d) {
				a[i] = err.Error() + " [" + d.Detail() + "]"
			}
		}
	}
	s.Log.Printf(format, a...)
}

// NewHTTPServer returns an http.Server bound to nothing (caller provides the listener).
func (s *Server) NewHTTPServer() *http.Server {
	return &http.Server{
		Handler:           s.Handler(),
		ReadHeaderTimeout: 10 * time.Second,
		ReadTimeout:       2 * time.Minute,
		WriteTimeout:      30 * time.Minute, // big pushes into M.E.Doc can take minutes
		IdleTimeout:       90 * time.Second,
		MaxHeaderBytes:    64 << 10,
	}
}

type statusWriter struct {
	http.ResponseWriter
	status int
}

func (w *statusWriter) WriteHeader(code int) {
	w.status = code
	w.ResponseWriter.WriteHeader(code)
}

func hostOK(host string) bool {
	h, _, err := net.SplitHostPort(host)
	if err != nil {
		h = host
	}
	h = strings.ToLower(h)
	return h == "127.0.0.1" || h == "localhost" || h == "[::1]" || h == "::1"
}

// Handler returns the routed handler with Host/Origin checks and CORS.
func (s *Server) Handler() http.Handler {
	routes := map[string]struct {
		method string
		h      func(*http.Request) (int, any)
	}{
		"/v1/info":   {http.MethodGet, s.info},
		"/v1/launch": {http.MethodPost, s.launch},
		"/v1/push":   {http.MethodPost, s.push},
		"/v1/status": {http.MethodPost, s.status},
		"/v1/show":   {http.MethodPost, s.show},
		"/v1/fields": {http.MethodPost, s.fields},
		// v1.1
		"/v1/calibrate": {http.MethodPost, s.calibrate},
		"/v1/template":  {http.MethodPost, s.template},
		// v1.2
		"/v1/incoming": {http.MethodPost, s.incoming},
		"/v1/read":     {http.MethodPost, s.read},
	}
	return http.HandlerFunc(func(rw http.ResponseWriter, r *http.Request) {
		start := time.Now()
		w := &statusWriter{ResponseWriter: rw, status: 200}
		origin := r.Header.Get("Origin")
		defer func() {
			s.logf("%s %s origin=%q -> %d (%s)", r.Method, r.URL.Path, origin, w.status, time.Since(start).Round(time.Millisecond))
		}()

		// DNS-rebinding guard: only loopback host names.
		if !hostOK(r.Host) {
			writeErr(w, http.StatusForbidden, medoc.Errf(medoc.CodeOriginDenied, "Недозволений Host %q", r.Host))
			return
		}
		rt, known := routes[r.URL.Path]

		if origin == "" {
			// curl, the single-instance probe: only GET /v1/info.
			if !(r.Method == http.MethodGet && r.URL.Path == "/v1/info") {
				writeErr(w, http.StatusForbidden, medoc.Errf(medoc.CodeOriginDenied, "Запит без Origin дозволений лише для GET /v1/info"))
				return
			}
		} else {
			if !s.Guard.Allowed(origin) {
				writeErr(w, http.StatusForbidden, medoc.Errf(medoc.CodeOriginDenied, "Сайту %s не дозволено передавати документи в M.E.Doc", origin))
				return
			}
			h := w.Header()
			h.Set("Access-Control-Allow-Origin", origin)
			h.Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
			h.Set("Access-Control-Allow-Headers", "Content-Type")
			h.Set("Access-Control-Allow-Private-Network", "true")
			h.Set("Access-Control-Max-Age", "600")
			h.Add("Vary", "Origin")
		}

		if r.Method == http.MethodOptions {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		if !known {
			writeErr(w, http.StatusNotFound, medoc.Errf(medoc.CodeNoSuchPath, "Невідома адреса %s", r.URL.Path))
			return
		}
		if r.Method != rt.method {
			w.Header().Set("Allow", rt.method+", OPTIONS")
			writeErr(w, http.StatusMethodNotAllowed, medoc.Errf(medoc.CodeMethod, "Метод %s не підтримується для %s", r.Method, r.URL.Path))
			return
		}
		if r.Body != nil {
			r.Body = http.MaxBytesReader(w, r.Body, MaxBody)
		}
		code, body := rt.h(r)
		writeJSON(w, code, body)
	})
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(code)
	enc := json.NewEncoder(w)
	enc.SetEscapeHTML(false)
	_ = enc.Encode(v)
}

type errResp struct {
	OK      bool   `json:"ok"`
	Error   string `json:"error"`
	Message string `json:"message"`
}

func errBody(e *medoc.Error) errResp { return errResp{OK: false, Error: e.Code, Message: e.Message} }

func writeErr(w http.ResponseWriter, code int, e *medoc.Error) { writeJSON(w, code, errBody(e)) }

// fail maps an error to (HTTP status, body). Protocol-level M.E.Doc failures
// are 200 with ok:false; only bad requests use 4xx.
func fail(e *medoc.Error) (int, any) {
	if e.Code == medoc.CodeBadRequest {
		return http.StatusBadRequest, errBody(e)
	}
	return http.StatusOK, errBody(e)
}

func decode(r *http.Request, v any) *medoc.Error {
	dec := json.NewDecoder(r.Body)
	if err := dec.Decode(v); err != nil {
		var mbe *http.MaxBytesError
		if errors.As(err, &mbe) {
			return medoc.Errf(medoc.CodeBadRequest, "Запит більший за %d МБ", MaxBody>>20)
		}
		return medoc.Errf(medoc.CodeBadRequest, "Неправильний JSON: %v", err)
	}
	return nil
}

// withApp creates App on the COM thread, runs fn and releases App.
func (s *Server) withApp(fn func(app medoc.App) *medoc.Error) *medoc.Error {
	var perr *medoc.Error
	err := s.COM.Do(func() {
		app, err := s.NewApp()
		if err != nil {
			s.logf("CreateObject: %v", err)
			perr = medoc.FromErr(err)
			return
		}
		defer app.Release()
		perr = fn(app)
	})
	if err != nil {
		s.logf("COM thread: %v", err)
		return medoc.Errf(medoc.CodeMedocError, "%v", err)
	}
	return perr
}

func (s *Server) info(r *http.Request) (int, any) {
	resp := infoResp{OK: true, Connector: s.Version, Features: Features}
	wait := s.InfoWait
	if wait <= 0 {
		wait = infoBusyWait
	}
	err := s.COM.TryDo(func() {
		app, err := s.NewApp()
		if err != nil {
			if !errors.Is(err, medoc.ErrNotFound) {
				s.logf("info: CreateObject: %v", err)
			}
			return
		}
		defer app.Release()
		v, err := app.GetPrgVersion()
		if err != nil {
			s.logf("info: GetPrgVersion: %v", err)
			return
		}
		ed, err1 := app.GetCurrEdrpou()
		dept, err2 := app.GetCurrDept()
		if err1 != nil || err2 != nil {
			s.logf("info: GetCurrEdrpou/GetCurrDept: %v / %v", err1, err2)
		}
		resp.Medoc, resp.Edrpou, resp.Dept, resp.Running = v, strings.TrimSpace(ed), strings.TrimSpace(dept), true
	}, wait)
	s.infoMu.Lock()
	defer s.infoMu.Unlock()
	if errors.Is(err, sta.ErrBusy) {
		// A long push holds the COM thread: answer with what we knew last.
		last := s.lastInfo
		last.OK, last.Connector, last.Busy, last.Features = true, s.Version, true, Features
		return http.StatusOK, last
	}
	if err != nil {
		s.logf("info: %v", err)
		return http.StatusOK, infoResp{OK: true, Connector: s.Version, Features: Features}
	}
	s.lastInfo = resp
	return http.StatusOK, resp
}

func (s *Server) launch(r *http.Request) (int, any) {
	if s.Launch == nil {
		return fail(medoc.Errf(medoc.CodeNotFound, "Запуск M.E.Doc не підтримується на цій системі"))
	}
	if err := s.Launch(); err != nil {
		s.logf("launch: %v", err)
		return fail(medoc.FromErr(err))
	}
	return http.StatusOK, map[string]any{"ok": true}
}

func (s *Server) push(r *http.Request) (int, any) {
	var req medoc.PushRequest
	if e := decode(r, &req); e != nil {
		return fail(e)
	}
	if e := req.Validate(); e != nil {
		return fail(e)
	}
	s.logf("push: %d doc(s), edrpou=%q dept=%q send=%d open=%v", len(req.Docs), req.Edrpou, req.Dept, req.Send, req.Open)
	var res *medoc.PushResult
	e := s.withApp(func(app medoc.App) *medoc.Error {
		var pe *medoc.Error
		res, pe = medoc.Push(app, &req, s.Log)
		return pe
	})
	if e != nil {
		body := map[string]any{"ok": false, "error": e.Code, "message": e.Message}
		if res != nil && len(res.Results) > 0 {
			body["results"] = res.Results
		}
		return http.StatusOK, body
	}
	okN := 0
	for _, d := range res.Results {
		if d.OK {
			okN++
		}
	}
	s.logf("push: done %d/%d ok, sent=%d", okN, len(res.Results), res.Sent)
	return http.StatusOK, struct {
		OK bool `json:"ok"`
		*medoc.PushResult
	}{true, res}
}

func (s *Server) status(r *http.Request) (int, any) {
	var req struct {
		IDs []string `json:"ids"`
	}
	if e := decode(r, &req); e != nil {
		return fail(e)
	}
	var st map[string]*medoc.DocStatus
	if e := s.withApp(func(app medoc.App) *medoc.Error {
		st = medoc.Statuses(app, req.IDs, s.Log)
		return nil
	}); e != nil {
		return fail(e)
	}
	return http.StatusOK, map[string]any{"ok": true, "statuses": st}
}

func (s *Server) show(r *http.Request) (int, any) {
	var req struct {
		ID string `json:"id"`
	}
	if e := decode(r, &req); e != nil {
		return fail(e)
	}
	if strings.TrimSpace(req.ID) == "" {
		return fail(medoc.Errf(medoc.CodeBadRequest, "Немає id"))
	}
	if e := s.withApp(func(app medoc.App) *medoc.Error {
		if err := app.ShowDocument(req.ID); err != nil {
			s.logf("ShowDocument(%s): %v", req.ID, err)
			return medoc.FromErr(err)
		}
		return nil
	}); e != nil {
		return fail(e)
	}
	return http.StatusOK, map[string]any{"ok": true}
}

func (s *Server) fields(r *http.Request) (int, any) {
	var req medoc.FieldsRequest
	if e := decode(r, &req); e != nil {
		return fail(e)
	}
	var out map[string][]string
	if e := s.withApp(func(app medoc.App) *medoc.Error {
		var pe *medoc.Error
		out, pe = medoc.Fields(app, &req, s.Log)
		return pe
	}); e != nil {
		return fail(e)
	}
	return http.StatusOK, map[string]any{"ok": true, "fields": out}
}

func (s *Server) calibrate(r *http.Request) (int, any) {
	var req medoc.CalibrateRequest
	if e := decode(r, &req); e != nil {
		return fail(e)
	}
	var res *medoc.CalibrateResult
	if e := s.withApp(func(app medoc.App) *medoc.Error {
		var pe *medoc.Error
		res, pe = medoc.Calibrate(app, &req, s.Log)
		return pe
	}); e != nil {
		return fail(e)
	}
	return http.StatusOK, struct {
		OK bool `json:"ok"`
		*medoc.CalibrateResult
	}{true, res}
}

func (s *Server) template(r *http.Request) (int, any) {
	var req struct {
		Blank string `json:"blank"`
	}
	if e := decode(r, &req); e != nil {
		return fail(e)
	}
	var xml string
	if e := s.withApp(func(app medoc.App) *medoc.Error {
		var pe *medoc.Error
		xml, pe = medoc.Template(app, req.Blank, s.Log)
		return pe
	}); e != nil {
		return fail(e)
	}
	return http.StatusOK, map[string]any{"ok": true, "xml": xml}
}

func (s *Server) incoming(r *http.Request) (int, any) {
	var req medoc.IncomingRequest
	if e := decode(r, &req); e != nil {
		return fail(e)
	}
	var res *medoc.IncomingResult
	if e := s.withApp(func(app medoc.App) *medoc.Error {
		var pe *medoc.Error
		res, pe = medoc.Incoming(app, &req, s.Log)
		return pe
	}); e != nil {
		return fail(e)
	}
	return http.StatusOK, struct {
		OK bool `json:"ok"`
		*medoc.IncomingResult
	}{true, res}
}

func (s *Server) read(r *http.Request) (int, any) {
	var req medoc.ReadRequest
	if e := decode(r, &req); e != nil {
		return fail(e)
	}
	if e := req.Validate(); e != nil {
		return fail(e)
	}
	var res *medoc.ReadResult
	if e := s.withApp(func(app medoc.App) *medoc.Error {
		var pe *medoc.Error
		res, pe = medoc.Read(app, &req, s.Log)
		return pe
	}); e != nil {
		return fail(e)
	}
	return http.StatusOK, struct {
		OK bool `json:"ok"`
		*medoc.ReadResult
	}{true, res}
}

// ProbeInfo is the single-instance check: does an HTTP server on addr answer
// /v1/info as HiveFirm Конектор?
func ProbeInfo(addr string, timeout time.Duration) (version string, ok bool) {
	c := &http.Client{Timeout: timeout}
	resp, err := c.Get(fmt.Sprintf("http://%s/v1/info", addr))
	if err != nil {
		return "", false
	}
	defer resp.Body.Close()
	var v struct {
		OK        bool   `json:"ok"`
		Connector string `json:"connector"`
	}
	if json.NewDecoder(resp.Body).Decode(&v) != nil || !v.OK || v.Connector == "" {
		return "", false
	}
	return v.Connector, true
}
