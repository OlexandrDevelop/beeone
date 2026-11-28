// Package mg is the driver of the «Хелп Мікро» protocol of the MG N707TS fiscal device.
//
// Sources: docs/роздріб/фіскальні-пристрої.md («Провайдер «Апаратний РРО MG (Хелп Мікро)»») and the
// manufacturer's protocol PDF referenced there (SHA-256 927a2ff5…): HTTP + JSON, HTTP Digest with
// realm "HTROM", the user is the operator number of the table Oper. Errors are objects {"err": …}
// with codes "xNN" (appendix 1 of the protocol).
package mg

import (
	"bytes"
	"context"
	"crypto/md5"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strconv"
	"strings"
	"sync"
	"time"
)

// FactoryPasswords are the factory passwords of operator 1 tried after the empty password.
// Neither the manufacturer's JSON protocol nor the operation manual 467261.001 ПЕ lists any operator
// password, so the list is empty: operator 1 with the empty password is the factory state.
var FactoryPasswords = []string{}

// Credentials of an operator of the table Oper (never the "service" user).
type Credentials struct {
	Operator int    `json:"operator"`
	Password string `json:"password"`
}

// User is the Digest user name: the operator number.
func (c Credentials) User() string { return strconv.Itoa(c.Operator) }

// Exchange is one request to the device as it goes to the journal: no headers, no credentials.
type Exchange struct {
	Method   string
	Resource string
	Status   int
	Duration time.Duration
	Body     string
	Err      string
}

// ErrUnauthorized means the device refused the credentials (HTTP 401 after a Digest answer).
var ErrUnauthorized = errors.New("mg: unauthorized")

// ErrNotMG means the address answered, but not as a «Хелп Мікро» device.
var ErrNotMG = errors.New("mg: not a Help Micro device")

// DeviceError is an {"err": …} answer of the device.
type DeviceError struct {
	Codes []string
	Raw   json.RawMessage
}

func (e *DeviceError) Error() string { return "mg: device error " + strings.Join(e.Codes, ",") }

// Client talks to one device address (host or host:port).
type Client struct {
	Address string
	Creds   Credentials
	HTTP    *http.Client
	// OnExchange receives every request for the journal.
	OnExchange func(Exchange)

	mu    sync.Mutex
	chal  map[string]string
	nc    int
	realm string
}

// New returns a client with a timeout per request.
func New(address string, creds Credentials, timeout time.Duration) *Client {
	return &Client{Address: address, Creds: creds, HTTP: &http.Client{Timeout: timeout}}
}

func (c *Client) url(resource string) string { return "http://" + c.Address + resource }

// Do sends a request; a 401 is answered once with Digest credentials.
func (c *Client) Do(ctx context.Context, method, resource string, body []byte) (int, []byte, error) {
	start := time.Now()
	status, data, err := c.do(ctx, method, resource, body)
	if c.OnExchange != nil {
		ex := Exchange{Method: method, Resource: resource, Status: status, Duration: time.Since(start), Body: clip(string(data), 4000)}
		if err != nil {
			ex.Err = err.Error()
		}
		c.OnExchange(ex)
	}
	return status, data, err
}

func clip(s string, n int) string {
	if len(s) > n {
		return s[:n] + "…"
	}
	return s
}

func (c *Client) do(ctx context.Context, method, resource string, body []byte) (int, []byte, error) {
	c.mu.Lock()
	cached := c.chal != nil
	c.mu.Unlock()
	resp, err := c.send(ctx, method, resource, body, cached)
	if err != nil {
		return 0, nil, err
	}
	if resp.StatusCode == http.StatusUnauthorized {
		challenge := parseChallenge(resp.Header.Get("WWW-Authenticate"))
		io.Copy(io.Discard, resp.Body)
		resp.Body.Close()
		if challenge == nil {
			return 401, nil, ErrNotMG
		}
		c.mu.Lock()
		c.chal, c.nc, c.realm = challenge, 0, challenge["realm"]
		c.mu.Unlock()
		resp, err = c.send(ctx, method, resource, body, true)
		if err != nil {
			return 0, nil, err
		}
		if resp.StatusCode == http.StatusUnauthorized {
			io.Copy(io.Discard, resp.Body)
			resp.Body.Close()
			c.mu.Lock()
			c.chal = nil
			c.mu.Unlock()
			return 401, nil, ErrUnauthorized
		}
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if err != nil {
		return resp.StatusCode, data, err
	}
	return resp.StatusCode, data, nil
}

// Realm of the last challenge ("HTROM" for the device).
func (c *Client) Realm() string {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.realm
}

func (c *Client) send(ctx context.Context, method, resource string, body []byte, auth bool) (*http.Response, error) {
	var reader io.Reader
	if body != nil {
		reader = bytes.NewReader(body)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.url(resource), reader)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "HiveFirm-Kasa")
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if auth {
		if header := c.authorization(method, resource); header != "" {
			req.Header.Set("Authorization", header)
		}
	}
	return c.HTTP.Do(req)
}

func md5hex(s string) string {
	sum := md5.Sum([]byte(s))
	return hex.EncodeToString(sum[:])
}

func (c *Client) authorization(method, uri string) string {
	c.mu.Lock()
	defer c.mu.Unlock()
	ch := c.chal
	if ch == nil {
		return ""
	}
	c.nc++
	nc := fmt.Sprintf("%08x", c.nc)
	cnonce := randomHex(8)
	ha1 := md5hex(c.Creds.User() + ":" + ch["realm"] + ":" + c.Creds.Password)
	ha2 := md5hex(method + ":" + uri)
	qop := ""
	for _, q := range strings.Split(ch["qop"], ",") {
		if strings.TrimSpace(q) == "auth" {
			qop = "auth"
		}
	}
	var response string
	if qop == "auth" {
		response = md5hex(ha1 + ":" + ch["nonce"] + ":" + nc + ":" + cnonce + ":auth:" + ha2)
	} else {
		response = md5hex(ha1 + ":" + ch["nonce"] + ":" + ha2)
	}
	parts := []string{
		fmt.Sprintf(`username="%s"`, c.Creds.User()),
		fmt.Sprintf(`realm="%s"`, ch["realm"]),
		fmt.Sprintf(`nonce="%s"`, ch["nonce"]),
		fmt.Sprintf(`uri="%s"`, uri),
		"algorithm=MD5",
		fmt.Sprintf(`response="%s"`, response),
	}
	if ch["opaque"] != "" {
		parts = append(parts, fmt.Sprintf(`opaque="%s"`, ch["opaque"]))
	}
	if qop != "" {
		parts = append(parts, "qop=auth", "nc="+nc, fmt.Sprintf(`cnonce="%s"`, cnonce))
	}
	return "Digest " + strings.Join(parts, ", ")
}

func randomHex(n int) string {
	b := make([]byte, n)
	rand.Read(b)
	return hex.EncodeToString(b)
}

// ParseDigest parses the parameters of a Digest header (challenge or answer).
func ParseDigest(header string) map[string]string {
	header = strings.TrimSpace(header)
	if len(header) < 7 || !strings.EqualFold(header[:7], "Digest ") {
		return nil
	}
	out := map[string]string{}
	rest := header[7:]
	for len(rest) > 0 {
		rest = strings.TrimLeft(rest, " ,")
		eq := strings.IndexByte(rest, '=')
		if eq < 0 {
			break
		}
		key := strings.ToLower(strings.TrimSpace(rest[:eq]))
		rest = rest[eq+1:]
		var value string
		if strings.HasPrefix(rest, `"`) {
			end := strings.IndexByte(rest[1:], '"')
			if end < 0 {
				value, rest = rest[1:], ""
			} else {
				value, rest = rest[1:end+1], rest[end+2:]
			}
		} else {
			end := strings.IndexByte(rest, ',')
			if end < 0 {
				value, rest = rest, ""
			} else {
				value, rest = rest[:end], rest[end:]
			}
		}
		out[key] = strings.TrimSpace(value)
	}
	return out
}

func parseChallenge(header string) map[string]string {
	ch := ParseDigest(header)
	if ch == nil || ch["nonce"] == "" {
		return nil
	}
	return ch
}

// errorCodes returns the codes of an "err" value: "x25", {"e":"x25"}, [{"e":"x25"}, …].
func errorCodes(raw json.RawMessage) []string {
	var text string
	if json.Unmarshal(raw, &text) == nil {
		if text == "" {
			return nil
		}
		return []string{text}
	}
	var one struct {
		E json.RawMessage `json:"e"`
	}
	if raw = bytes.TrimSpace(raw); len(raw) > 0 && raw[0] == '{' && json.Unmarshal(raw, &one) == nil {
		return errorCodes(one.E)
	}
	var many []json.RawMessage
	if json.Unmarshal(raw, &many) == nil {
		var out []string
		for _, item := range many {
			out = append(out, errorCodes(item)...)
		}
		return out
	}
	return nil
}

// DeviceErr returns the device error of an answer object, nil when "err" is absent or empty.
func DeviceErr(data []byte) *DeviceError {
	var obj map[string]json.RawMessage
	if json.Unmarshal(data, &obj) != nil {
		return nil
	}
	raw, ok := obj["err"]
	if !ok {
		return nil
	}
	codes := errorCodes(raw)
	if len(codes) == 0 {
		return nil
	}
	return &DeviceError{Codes: codes, Raw: raw}
}

// JSON performs a request and decodes a JSON answer; a device error is returned as *DeviceError.
func (c *Client) JSON(ctx context.Context, method, resource string, body []byte, out any) error {
	status, data, err := c.Do(ctx, method, resource, body)
	if err != nil {
		return err
	}
	if status != http.StatusOK {
		return fmt.Errorf("mg: HTTP %d for %s", status, resource)
	}
	if de := DeviceErr(data); de != nil {
		return de
	}
	if out == nil {
		return nil
	}
	if err := json.Unmarshal(data, out); err != nil {
		return fmt.Errorf("mg: bad JSON from %s: %w", resource, err)
	}
	return nil
}

// State is the answer of GET /cgi/state.
type State map[string]any

// Valid tells whether the answer is a device state: JSON with model, serial and FskMode.
func (s State) Valid() bool {
	_, m := s["model"]
	_, n := s["serial"]
	_, f := s["FskMode"]
	return m && n && f
}

func (s State) str(key string) string {
	if v, ok := s[key]; ok && v != nil {
		return fmt.Sprint(v)
	}
	return ""
}

func (s State) num(key string) float64 {
	if v, ok := s[key].(float64); ok {
		return v
	}
	return 0
}

func (s State) Model() string  { return s.str("model") }
func (s State) Serial() string { return s.str("serial") }

// Errors of the state ("err" array).
func (s State) Errors() []string {
	raw, _ := json.Marshal(s["err"])
	return errorCodes(raw)
}

// Printable: printing is possible only in fiscal mode without errors.
func (s State) Printable() bool { return s.num("FskMode") == 1 && len(s.Errors()) == 0 }

// Time of the device clock (Unix seconds).
func (s State) Time() time.Time { return time.Unix(int64(s.num("time")), 0) }

// CurrZ is the number of the current daily report.
func (s State) CurrZ() int { return int(s.num("currZ")) }

// GetState reads /cgi/state; an answer without model, serial and FskMode is ErrNotMG.
func (c *Client) GetState(ctx context.Context) (State, error) {
	status, data, err := c.Do(ctx, http.MethodGet, "/cgi/state", nil)
	if err != nil {
		return nil, err
	}
	if status != http.StatusOK {
		return nil, ErrNotMG
	}
	var st State
	if json.Unmarshal(data, &st) != nil || !st.Valid() {
		return nil, ErrNotMG
	}
	return st, nil
}

// FiscalNumber is dev_fn of /cgi/dev_info, the serial number when the device has none.
func (c *Client) FiscalNumber(ctx context.Context, serial string) string {
	var info map[string]any
	if c.JSON(ctx, http.MethodGet, "/cgi/dev_info", nil, &info) == nil {
		if fn := strings.TrimSpace(fmt.Sprint(info["dev_fn"])); fn != "" && info["dev_fn"] != nil {
			return fn
		}
	}
	return serial
}

// Table reads a multi-row table (/cgi/tbl/Tax, /cgi/tbl/Pay).
func (c *Client) Table(ctx context.Context, name string) ([]map[string]any, error) {
	var rows []map[string]any
	if err := c.JSON(ctx, http.MethodGet, "/cgi/tbl/"+name, nil, &rows); err != nil {
		return nil, err
	}
	return rows, nil
}

// Tape reads the receipt tape (GET /cgi/chk): an array of tape objects.
func (c *Client) Tape(ctx context.Context) ([]map[string]any, error) {
	var rows []map[string]any
	if err := c.JSON(ctx, http.MethodGet, "/cgi/chk", nil, &rows); err != nil {
		return nil, err
	}
	return rows, nil
}

// SetClock calls /cgi/proc/setclock with ISODate in the local time of the device.
func (c *Client) SetClock(ctx context.Context, t time.Time) error {
	return c.JSON(ctx, http.MethodGet, "/cgi/proc/setclock?"+t.Format("2006-01-02T15:04:05"), nil, nil)
}

// Procedures lists the procedures of the device (GET /cgi/proc).
func (c *Client) Procedures(ctx context.Context) ([]string, error) {
	var raw []json.RawMessage
	if err := c.JSON(ctx, http.MethodGet, "/cgi/proc", nil, &raw); err != nil {
		return nil, err
	}
	var out []string
	for _, item := range raw {
		var name string
		if json.Unmarshal(item, &name) == nil {
			out = append(out, name)
			continue
		}
		var obj map[string]any
		if json.Unmarshal(item, &obj) == nil {
			for _, key := range []string{"id", "name", "Name"} {
				if v, ok := obj[key].(string); ok && v != "" {
					out = append(out, v)
					break
				}
			}
		}
	}
	return out, nil
}

// DrawerProcedure picks the cash drawer procedure from the list of the device.
func DrawerProcedure(procs []string) string {
	for _, p := range procs {
		l := strings.ToLower(p)
		if strings.Contains(l, "drawer") || strings.Contains(l, "box") || strings.Contains(l, "ящ") || strings.Contains(l, "скрин") {
			return p
		}
	}
	return ""
}

// Messages for the cashier (programa-kasy.md «Поведінка при помилці», фіскальні-пристрої.md).
const (
	MsgPaper   = "Закінчився папір — вставте рулон і натисніть „Повторити“"
	MsgPending = "Вставте папір — чек допечатається"
	MsgShift24 = "Зміна апарата перевищила 24 години: закрийте зміну"
	MsgCover   = "Закрийте кришку апарата і повторіть"
)

var errorTexts = map[string]string{
	"x25": MsgPaper,
	"x8A": MsgPaper,
	"x8B": MsgPaper,
	"xD3": MsgShift24,
	"x32": "Неправильний пароль оператора апарата",
	"xC1": "Ставку ПДВ не запрограмовано в апараті",
	"xC3": "Апарат не у фіскальному режимі",
	"xF1": "Вид оплати не запрограмовано в апараті",
	"xDF": "Сума оплати не відповідає сумі чека",
	"xF7": "Чек для копії не знайдено",
}

// Message translates device error codes into a text for the cashier.
func Message(codes []string) string {
	var out []string
	for _, code := range codes {
		text, ok := errorTexts[code]
		if !ok {
			l := strings.ToLower(code)
			switch {
			case strings.Contains(l, "крыш") || strings.Contains(l, "криш") || strings.Contains(l, "cover"):
				text = MsgCover
			case strings.Contains(l, "бумаг") || strings.Contains(l, "папір") || strings.Contains(l, "paper"):
				text = MsgPaper
			default:
				text = "Помилка апарата MG: " + code
			}
		}
		dup := false
		for _, o := range out {
			dup = dup || o == text
		}
		if !dup {
			out = append(out, text)
		}
	}
	return strings.Join(out, "; ")
}
