// Package server is the local HTTP interface of the cash program for the page of the cashier workplace.
//
// Source: docs/роздріб/програма-каси.md «Зв'язок зі сторінкою РМК»: only 127.0.0.1, port 17917 (when busy
// 17918…17927); CORS only for the HiveFirm site the program is paired with, and
// Access-Control-Allow-Private-Network: true; HTTP JSON POST /v1/<command> and the event channel
// WebSocket /v1/events; commands without a valid session key are refused.
package server

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"time"

	"beeone_app/agent/core"
)

// FirstPort and LastPort of the program.
const (
	FirstPort = 17917
	LastPort  = 17927
)

// SessionHeader carries the session key of the page.
const SessionHeader = "X-HiveFirm-Session"

// Server is the HTTP interface.
type Server struct {
	Core *core.Core
	Port int

	mu      sync.Mutex
	clients map[*wsConn]bool
}

// Listen takes the first free port of 17917…17927 (or the given one) on 127.0.0.1.
func Listen(first, last int) (net.Listener, int, error) {
	var lastErr error
	for port := first; port <= last; port++ {
		l, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", port))
		if err == nil {
			return l, port, nil
		}
		lastErr = err
	}
	return nil, 0, lastErr
}

// New returns the server and connects the event channel to the core.
func New(c *core.Core, port int) *Server {
	s := &Server{Core: c, Port: port, clients: map[*wsConn]bool{}}
	c.Broadcast = s.broadcast
	return s
}

// Serve serves until the listener is closed.
func (s *Server) Serve(l net.Listener) error {
	srv := &http.Server{Handler: s, ReadHeaderTimeout: 10 * time.Second}
	return srv.Serve(l)
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	json.NewEncoder(w).Encode(v)
}

func writeError(w http.ResponseWriter, err error) {
	var ce *core.Error
	if errors.As(err, &ce) {
		out := map[string]any{"ok": false, "error": ce.Code, "message": ce.Message}
		for k, v := range ce.Extra {
			out[k] = v
		}
		writeJSON(w, ce.Status, out)
		return
	}
	writeJSON(w, http.StatusInternalServerError, map[string]any{"ok": false, "error": "internal", "message": err.Error()})
}

// localOrigin: http pages are accepted only from the local machine (development of the site).
func secureOrigin(origin string) bool {
	u, err := url.Parse(origin)
	if err != nil || u.Host == "" || u.Path != "" {
		return false
	}
	if u.Scheme == "https" {
		return true
	}
	host := u.Hostname()
	return u.Scheme == "http" && (host == "localhost" || host == "127.0.0.1" || host == "::1")
}

// originAllowed: the paired site only. Before the first pairing the site is unknown: a secure page may
// call status and pair; every other command still needs a session key, which only pairing gives.
func (s *Server) originAllowed(origin string) bool {
	if origin == "" {
		return true // not a browser page; commands still need the session key
	}
	site := s.Core.Store.Get().Site
	if site != "" {
		return strings.EqualFold(strings.TrimRight(origin, "/"), site)
	}
	return secureOrigin(origin)
}

// hostAllowed defends against DNS rebinding: only the loopback names of this port.
func (s *Server) hostAllowed(host string) bool {
	h, p, err := net.SplitHostPort(host)
	if err != nil {
		return false
	}
	return p == fmt.Sprint(s.Port) && (h == "127.0.0.1" || h == "localhost")
}

func (s *Server) cors(w http.ResponseWriter, origin string) {
	if origin == "" {
		return
	}
	h := w.Header()
	h.Set("Access-Control-Allow-Origin", origin)
	h.Set("Vary", "Origin")
	h.Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
	h.Set("Access-Control-Allow-Headers", "Content-Type, "+SessionHeader+", X-HiveFirm-Server-Version")
	h.Set("Access-Control-Allow-Private-Network", "true")
	h.Set("Access-Control-Max-Age", "600")
}

func (s *Server) authorized(r *http.Request) bool {
	key := r.Header.Get(SessionHeader)
	if key == "" {
		key = r.URL.Query().Get("session")
	}
	return s.Core.Store.ValidSession(key)
}

// ServeHTTP routes the commands.
func (s *Server) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	origin := r.Header.Get("Origin")
	if !s.hostAllowed(r.Host) {
		writeJSON(w, http.StatusForbidden, map[string]any{"ok": false, "error": "host", "message": "Неприпустима адреса програми каси"})
		return
	}
	if !s.originAllowed(origin) {
		s.Core.J.Warn("agent.cors", "Запит з чужого сайту відхилено", map[string]any{"origin": origin, "path": r.URL.Path})
		writeJSON(w, http.StatusForbidden, map[string]any{"ok": false, "error": "origin", "message": "Сайт не має доступу до програми каси"})
		return
	}
	s.cors(w, origin)
	if r.Method == http.MethodOptions {
		w.WriteHeader(http.StatusNoContent)
		return
	}
	if v := r.Header.Get("X-HiveFirm-Server-Version"); v != "" {
		s.Core.NoteServerVersion(v)
	}
	path := r.URL.Path
	switch {
	case path == "/v1/status":
		writeJSON(w, http.StatusOK, s.Core.Status(r.Context(), s.authorized(r)))
		return
	case path == "/v1/pair" && r.Method == http.MethodPost:
		var in struct {
			Token string `json:"token"`
		}
		if decode(r, &in) != nil || in.Token == "" {
			writeJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": "token", "message": "Передайте ключ сполучення"})
			return
		}
		session, err := s.Core.Pair(r.Context(), in.Token, origin)
		if err != nil {
			writeError(w, err)
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"ok": true, "session": session, "agent_id": s.Core.Store.Get().AgentID})
		return
	}
	if !s.authorized(r) {
		writeJSON(w, http.StatusUnauthorized, map[string]any{"ok": false, "error": "session", "message": core.MsgNotPaired})
		return
	}
	if path == "/v1/events" {
		s.events(w, r)
		return
	}
	if r.Method != http.MethodPost {
		writeJSON(w, http.StatusMethodNotAllowed, map[string]any{"ok": false, "error": "method"})
		return
	}
	ctx := r.Context()
	switch {
	case path == "/v1/discover":
		writeJSON(w, http.StatusOK, s.Core.Discover(ctx))
	case path == "/v1/device/credentials":
		var in struct {
			Operator int    `json:"operator"`
			Password string `json:"password"`
		}
		if decode(r, &in) != nil {
			writeJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": "body"})
			return
		}
		dev, err := s.Core.SetCredentials(ctx, in.Operator, in.Password)
		if err != nil {
			writeError(w, err)
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"ok": true, "device": dev})
	case path == "/v1/device/select":
		var in struct {
			Serial string `json:"serial"`
		}
		decode(r, &in)
		dev, err := s.Core.Select(ctx, in.Serial)
		if err != nil {
			writeError(w, err)
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"ok": true, "device": dev})
	case path == "/v1/fiscal/tables":
		out, err := s.Core.Tables(ctx)
		if err != nil {
			writeError(w, err)
			return
		}
		out["ok"] = true
		writeJSON(w, http.StatusOK, out)
	case strings.HasPrefix(path, "/v1/fiscal/"):
		var in struct {
			Task core.Task `json:"task"`
		}
		if decode(r, &in) != nil {
			writeJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": "body"})
			return
		}
		if in.Task == nil {
			in.Task = core.Task{}
		}
		out, err := s.Core.Fiscal(ctx, strings.TrimPrefix(path, "/v1/fiscal/"), in.Task)
		if err != nil {
			writeError(w, err)
			return
		}
		writeJSON(w, http.StatusOK, out)
	case path == "/v1/drawer/open":
		if err := s.Core.Drawer(ctx); err != nil {
			writeError(w, err)
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"ok": true})
	case path == "/v1/diagnostics":
		out := s.Core.Diagnostics(ctx)
		out["ok"] = true
		writeJSON(w, http.StatusOK, out)
	default:
		writeJSON(w, http.StatusNotFound, map[string]any{"ok": false, "error": "command"})
	}
}

func decode(r *http.Request, v any) error {
	data, err := io.ReadAll(io.LimitReader(r.Body, 4<<20))
	if err != nil {
		return err
	}
	if len(strings.TrimSpace(string(data))) == 0 {
		return nil
	}
	return json.Unmarshal(data, v)
}

// ---------------------------------------------------------------- events

func (s *Server) events(w http.ResponseWriter, r *http.Request) {
	conn, err := upgrade(w, r)
	if err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": "websocket"})
		return
	}
	s.mu.Lock()
	s.clients[conn] = true
	s.mu.Unlock()
	conn.send(map[string]any{"type": "hello", "version": s.Core.Opt.Version})
	conn.readLoop()
	s.mu.Lock()
	delete(s.clients, conn)
	s.mu.Unlock()
	conn.close()
}

func (s *Server) broadcast(event map[string]any) {
	s.mu.Lock()
	clients := make([]*wsConn, 0, len(s.clients))
	for c := range s.clients {
		clients = append(clients, c)
	}
	s.mu.Unlock()
	for _, c := range clients {
		if c.send(event) != nil {
			c.close()
		}
	}
}

// Shutdown closes the event connections.
func (s *Server) Shutdown(ctx context.Context) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for c := range s.clients {
		c.close()
	}
}
