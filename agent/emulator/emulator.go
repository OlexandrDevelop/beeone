// Package emulator emulates the MG N707TS device over the «Хелп Мікро» protocol for the tests.
//
// It serves /cgi/state, /cgi/dev_info, /cgi/chk (POST receipt, GET tape), /cgi/tbl/Tax|Pay, /cgi/proc
// (printreport, setclock, the drawer), HTTP Digest (realm HTROM, qop auth) and SSDP, and the error modes
// of the tests: no paper, shift over 24 hours, pending printing, the connection dropped after the receipt.
// /emu/* (without authentication) controls the modes and shows the tape for the tests.
package emulator

import (
	"crypto/md5"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"net"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"

	"beeone_app/agent/mg"
)

// Realm of the device.
const Realm = "HTROM"

// Options of the emulator.
type Options struct {
	Model        string
	Serial       string
	FiscalNumber string
	// Operators: number → password of the table Oper.
	Operators map[int]string
	// ClockOffset shifts the clock of the device.
	ClockOffset time.Duration
}

// Mode is the error mode set by the tests.
type Mode struct {
	Paper   bool `json:"paper"`
	Shift24 bool `json:"shift24"`
	Pending bool `json:"pending"`
	// Drop: the next N receipts are registered, but the connection is closed without an answer.
	Drop int `json:"drop"`
}

// Request is one request seen by the emulator (for the tests: the Digest user, never the password).
type Request struct {
	Method string `json:"method"`
	URI    string `json:"uri"`
	User   string `json:"user"`
	Status int    `json:"status"`
}

// Emulator is the state of the device.
type Emulator struct {
	opts Options

	mu       sync.Mutex
	mode     Mode
	tape     []map[string]any
	nextID   int
	chkNo    int
	di       int
	currZ    int
	jrnTime  int64
	nonces   map[string]bool
	requests []Request
	drawer   int
	reports  []int
}

// New returns an emulator.
func New(opts Options) *Emulator {
	if opts.Model == "" {
		opts.Model = "MG N707TS"
	}
	if opts.Serial == "" {
		opts.Serial = "MG00000001"
	}
	if opts.FiscalNumber == "" {
		opts.FiscalNumber = "4000000001"
	}
	if opts.Operators == nil {
		opts.Operators = map[int]string{1: ""}
	}
	return &Emulator{opts: opts, nextID: 1, chkNo: 1, di: 1000, currZ: 1, nonces: map[string]bool{}}
}

// Tax is the table Tax of the emulator.
var Tax = []map[string]any{
	{"Id": 1, "Prc": 20, "Extra": 0},
	{"Id": 2, "Prc": 7, "Extra": 0},
	{"Id": 3, "Prc": 0, "Extra": 0},
}

// Pay is the table Pay of the emulator.
var Pay = []map[string]any{
	{"id": 1, "Param": 35, "Name": "Готівка"},
	{"id": 2, "Param": 17, "Name": "Картка"},
	{"id": 3, "Param": 0, "Name": ""},
}

// Procedures of the emulator (GET /cgi/proc).
var Procedures = []map[string]any{{"id": "printreport"}, {"id": "setclock"}, {"id": "opendrawer"}, {"id": "getjrnroom"}}

func (e *Emulator) now() time.Time { return time.Now().Add(e.opts.ClockOffset) }

func randomHex(n int) string {
	b := make([]byte, n)
	rand.Read(b)
	return hex.EncodeToString(b)
}

func md5hex(s string) string {
	sum := md5.Sum([]byte(s))
	return hex.EncodeToString(sum[:])
}

// authorize checks the Digest answer; the user is the operator number.
func (e *Emulator) authorize(r *http.Request) (string, bool) {
	p := mg.ParseDigest(r.Header.Get("Authorization"))
	if p == nil {
		return "", false
	}
	e.mu.Lock()
	known := e.nonces[p["nonce"]]
	e.mu.Unlock()
	op, err := strconv.Atoi(p["username"])
	password, exists := e.opts.Operators[op]
	if !known || err != nil || !exists || p["realm"] != Realm || p["uri"] != r.URL.RequestURI() {
		return p["username"], false
	}
	ha1 := md5hex(p["username"] + ":" + Realm + ":" + password)
	ha2 := md5hex(r.Method + ":" + p["uri"])
	want := md5hex(ha1 + ":" + p["nonce"] + ":" + ha2)
	if p["qop"] == "auth" {
		want = md5hex(ha1 + ":" + p["nonce"] + ":" + p["nc"] + ":" + p["cnonce"] + ":auth:" + ha2)
	}
	return p["username"], want == p["response"]
}

func (e *Emulator) challenge(w http.ResponseWriter) {
	nonce := randomHex(16)
	e.mu.Lock()
	e.nonces[nonce] = true
	e.mu.Unlock()
	w.Header().Set("WWW-Authenticate", fmt.Sprintf(`Digest realm="%s", nonce="%s", opaque="%s", stale="FALSE", algorithm="md5", qop="auth"`, Realm, nonce, randomHex(4)))
	w.Header().Set("Content-Type", "text/html")
	w.WriteHeader(http.StatusUnauthorized)
	io.WriteString(w, "<html><body><h1>LW-HTTP server error</h1><h2>401 Unauthorized</h2></body></html>")
}

func (e *Emulator) record(r *http.Request, user string, status int) {
	e.mu.Lock()
	e.requests = append(e.requests, Request{Method: r.Method, URI: r.URL.RequestURI(), User: user, Status: status})
	e.mu.Unlock()
}

func writeJSON(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-cache")
	json.NewEncoder(w).Encode(v)
}

func deviceErr(codes ...string) map[string]any {
	var list []map[string]any
	for _, c := range codes {
		list = append(list, map[string]any{"e": c})
	}
	return map[string]any{"err": list}
}

// ServeHTTP serves the protocol and the control resources.
func (e *Emulator) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if strings.HasPrefix(r.URL.Path, "/emu/") {
		e.control(w, r)
		return
	}
	if !strings.HasPrefix(r.URL.Path, "/cgi/") {
		http.NotFound(w, r)
		return
	}
	user, ok := e.authorize(r)
	if !ok {
		e.record(r, user, 401)
		e.challenge(w)
		return
	}
	e.record(r, user, 200)
	op, _ := strconv.Atoi(user)
	path := r.URL.Path
	switch {
	case path == "/cgi/state" && r.Method == http.MethodGet:
		writeJSON(w, e.state())
	case path == "/cgi/dev_info" && r.Method == http.MethodGet:
		writeJSON(w, map[string]any{"dev_zn": e.opts.Serial, "dev_ver": "emulator", "dev_fn": e.opts.FiscalNumber, "prot": 1})
	case path == "/cgi/tbl/Tax":
		writeJSON(w, Tax)
	case path == "/cgi/tbl/Pay":
		writeJSON(w, Pay)
	case path == "/cgi/chk" && r.Method == http.MethodGet:
		writeJSON(w, e.readTape(r.URL.Query().Get("id")))
	case path == "/cgi/chk" && r.Method == http.MethodPost:
		e.receipt(w, r, op)
	case path == "/cgi/proc":
		writeJSON(w, Procedures)
	case strings.HasPrefix(path, "/cgi/proc/"):
		e.procedure(w, r, strings.TrimPrefix(path, "/cgi/proc/"))
	default:
		writeJSON(w, deviceErr("x33"))
	}
}

func (e *Emulator) state() map[string]any {
	e.mu.Lock()
	defer e.mu.Unlock()
	errs := []any{}
	if e.mode.Paper {
		errs = append(errs, map[string]any{"e": "x25"})
	}
	if e.mode.Shift24 {
		errs = append(errs, map[string]any{"e": "xD3"})
	}
	last := 0
	if len(e.tape) > 0 {
		last = e.tape[len(e.tape)-1]["id"].(int)
	}
	return map[string]any{"model": e.opts.Model, "name": e.opts.Serial, "serial": e.opts.Serial, "time": e.now().Unix(),
		"chkId": last, "JrnTime": e.jrnTime, "currZ": e.currZ, "IsWrk": 1, "FskMode": 1, "CurrDI": e.di, "err": errs}
}

func (e *Emulator) readTape(after string) []map[string]any {
	e.mu.Lock()
	defer e.mu.Unlock()
	from, _ := strconv.Atoi(after)
	out := []map[string]any{}
	for _, obj := range e.tape {
		if obj["id"].(int) > from {
			out = append(out, obj)
		}
	}
	return out
}

var codeRe = regexp.MustCompile(`^[0-9]{1,13}$`)

// plain prints a JSON number without an exponent (fmt prints 4820000000000 as 4.82e+12).
func plain(v any) string {
	if f, ok := v.(float64); ok {
		return strconv.FormatFloat(f, 'f', -1, 64)
	}
	return fmt.Sprint(v)
}

func round(v float64, places int) float64 {
	p := math.Pow(10, float64(places))
	return math.Round(v*p) / p
}

func decimals(v float64, places int) bool { return math.Abs(round(v, places)-v) < 1e-9 }

// build validates a receipt and returns the rows of the tape object, or the error codes.
func build(kind string, rows []map[string]map[string]any) ([]map[string]any, []string) {
	var out []map[string]any
	total, paid := 0.0, 0.0
	lastSale := 0.0
	for _, row := range rows {
		for typ, f := range row {
			switch {
			case typ == "C" || typ == "N":
				if typ == "C" {
					out = append(out, map[string]any{"C": map[string]any{"cm": f["cm"]}})
				}
			case typ == "S" && (kind == "F" || kind == "R"):
				price, ok := f["price"].(float64)
				if !ok {
					return nil, []string{"x01"}
				}
				qty := 1.0
				if q, ok := f["qty"].(float64); ok {
					qty = q
				}
				if !decimals(qty, 3) || qty <= 0 {
					return nil, []string{"xEB"}
				}
				if !decimals(price, 2) || price < 0 {
					return nil, []string{"xED"}
				}
				if !codeRe.MatchString(plain(f["code"])) {
					return nil, []string{"xC2"}
				}
				tax, _ := f["tax"].(float64)
				if tax != 0 && (tax < 1 || int(tax) > len(Tax)) {
					return nil, []string{"xC1"}
				}
				sum := round(qty*price, 2)
				if sum == 0 {
					return nil, []string{"xE8"}
				}
				lastSale = sum
				total += sum
				s := map[string]any{"code": f["code"], "name": f["name"], "qty": qty, "price": price, "tax": int(tax), "sum": sum}
				out = append(out, map[string]any{"S": s})
			case typ == "D" && (kind == "F" || kind == "R"):
				var sum float64
				if v, ok := f["sum"].(float64); ok {
					sum = v
				} else if p, ok := f["prc"].(float64); ok {
					base := lastSale
					if f["all"] != nil {
						base = total
					}
					sum = round(base*p/100, 2)
				} else {
					return nil, []string{"xD5"}
				}
				total = round(total+sum, 2)
				out = append(out, map[string]any{"D": map[string]any{"sum": sum}})
			case typ == "P" && (kind == "F" || kind == "R"):
				p := map[string]any{}
				sum, ok := f["sum"].(float64)
				if !ok {
					sum = round(total-paid, 2)
				}
				p["sum"] = sum
				if no, ok := f["no"].(float64); ok {
					if no < 1 || int(no) > len(Pay) || Pay[int(no)-1]["Param"].(int)&1 == 0 {
						return nil, []string{"xF1"}
					}
					p["no"] = int(no)
				}
				for _, k := range []string{"rrn", "card"} {
					if v, ok := f[k]; ok {
						p[k] = v
					}
				}
				paid = round(paid+sum, 2)
				out = append(out, map[string]any{"P": p})
			case typ == "IO" && kind == "IO":
				sum, ok := f["sum"].(float64)
				if !ok || sum == 0 {
					return nil, []string{"xDF"}
				}
				out = append(out, map[string]any{"IO": map[string]any{"sum": sum}})
			default:
				return nil, []string{"xC2"}
			}
		}
	}
	if kind == "F" || kind == "R" {
		if total <= 0 {
			return nil, []string{"xDD"}
		}
		if paid+1e-9 < total {
			return nil, []string{"xDF"}
		}
	}
	return out, nil
}

func (e *Emulator) receipt(w http.ResponseWriter, r *http.Request, op int) {
	data, _ := io.ReadAll(io.LimitReader(r.Body, 1<<20))
	var doc map[string][]map[string]map[string]any
	if err := json.Unmarshal(data, &doc); err != nil || len(doc) != 1 {
		writeJSON(w, deviceErr("xC2"))
		return
	}
	var kind string
	var rows []map[string]map[string]any
	for k, v := range doc {
		kind, rows = k, v
	}
	e.mu.Lock()
	mode := e.mode
	e.mu.Unlock()
	if kind == "L" {
		e.mu.Lock()
		empty := len(e.tape) == 0
		e.mu.Unlock()
		if empty {
			writeJSON(w, deviceErr("xF7"))
			return
		}
		writeJSON(w, map[string]any{})
		return
	}
	if kind != "F" && kind != "R" && kind != "IO" {
		writeJSON(w, deviceErr("xC2"))
		return
	}
	// 1. paper is checked before anything else; 2. the receipt is analysed.
	if mode.Paper {
		writeJSON(w, deviceErr("x25"))
		return
	}
	if mode.Shift24 {
		writeJSON(w, deviceErr("xD3"))
		return
	}
	lines, codes := build(kind, rows)
	if codes != nil {
		writeJSON(w, deviceErr(codes...))
		return
	}
	e.mu.Lock()
	obj := map[string]any{kind: lines, "no": e.chkNo, "DI": e.di + 1, "datetime": e.now().Unix(), "id": e.nextID, "oper_id": op}
	if mode.Pending {
		obj["pending"] = 1
	}
	e.chkNo++
	e.di++
	e.nextID += 1 + len(lines)
	if e.jrnTime == 0 {
		e.jrnTime = e.now().Unix()
	}
	e.tape = append(e.tape, obj)
	drop := e.mode.Drop > 0
	if drop {
		e.mode.Drop--
	}
	e.mu.Unlock()
	if drop {
		if hj, ok := w.(http.Hijacker); ok {
			if conn, _, err := hj.Hijack(); err == nil {
				conn.Close()
				return
			}
		}
	}
	writeJSON(w, obj)
}

func (e *Emulator) procedure(w http.ResponseWriter, r *http.Request, name string) {
	param := r.URL.RawQuery
	e.mu.Lock()
	defer e.mu.Unlock()
	switch name {
	case "printreport":
		if e.mode.Paper {
			writeJSON(w, deviceErr("x25"))
			return
		}
		no, err := strconv.Atoi(param)
		if err != nil || (no != 0 && no != 1 && no != 10) {
			writeJSON(w, deviceErr("xC2"))
			return
		}
		e.reports = append(e.reports, no)
		if no == 0 {
			// the day goes to the fiscal memory and the tape is cleared (transfer to the tax service succeeds)
			e.currZ++
			e.mode.Shift24 = false
			e.tape, e.jrnTime = nil, 0
		}
		writeJSON(w, map[string]any{})
	case "setclock":
		t, err := time.ParseInLocation("2006-01-02T15:04:05", param, time.Local)
		if err != nil {
			writeJSON(w, deviceErr("xC2"))
			return
		}
		e.opts.ClockOffset = time.Until(t)
		writeJSON(w, map[string]any{})
	case "opendrawer":
		e.drawer++
		writeJSON(w, map[string]any{})
	case "getjrnroom":
		writeJSON(w, map[string]any{"Total": 65520, "Used": e.nextID})
	default:
		writeJSON(w, deviceErr("x33"))
	}
}

func (e *Emulator) control(w http.ResponseWriter, r *http.Request) {
	switch r.URL.Path {
	case "/emu/mode":
		if r.Method == http.MethodPost {
			e.mu.Lock()
			json.NewDecoder(r.Body).Decode(&e.mode)
			e.mu.Unlock()
		}
		e.mu.Lock()
		defer e.mu.Unlock()
		writeJSON(w, e.mode)
	case "/emu/tape":
		e.mu.Lock()
		defer e.mu.Unlock()
		writeJSON(w, e.tape)
	case "/emu/stats":
		e.mu.Lock()
		defer e.mu.Unlock()
		receipts := 0
		for _, obj := range e.tape {
			if obj["no"] != nil {
				receipts++
			}
		}
		writeJSON(w, map[string]any{"requests": e.requests, "drawer": e.drawer, "reports": e.reports, "receipts": receipts,
			"clock_offset_s": int(e.opts.ClockOffset.Seconds()), "currZ": e.currZ})
	default:
		http.NotFound(w, r)
	}
}

// ServeSSDP answers M-SEARCH of help-micro types on the UDP connection until it is closed.
func (e *Emulator) ServeSSDP(conn *net.UDPConn, httpAddr string) {
	buf := make([]byte, 2048)
	for {
		n, from, err := conn.ReadFromUDP(buf)
		if err != nil {
			return
		}
		msg := string(buf[:n])
		if !strings.HasPrefix(msg, "M-SEARCH") {
			continue
		}
		st := ""
		for _, line := range strings.Split(msg, "\r\n") {
			if i := strings.IndexByte(line, ':'); i > 0 && strings.EqualFold(strings.TrimSpace(line[:i]), "ST") {
				st = strings.TrimSpace(line[i+1:])
			}
		}
		if !strings.Contains(st, "help-micro") && st != "upnp:rootdevice" && st != "ssdp:all" {
			continue
		}
		if st == "upnp:rootdevice" || st == "ssdp:all" {
			st = "urn:help-micro.kiev.ua:device:webdev:1"
		}
		answer := "HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age=1800\r\nEXT:\r\nLOCATION: http://" + httpAddr + "/\r\nSERVER: HTROM/1.0 UPnP/1.0\r\nST: " + st +
			"\r\nUSN: uuid:" + e.opts.Serial + "::" + st + "\r\n\r\n"
		conn.WriteToUDP([]byte(answer), from)
	}
}
