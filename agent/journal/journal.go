// Package journal is the local ring journal of the cash program and its delivery to the server.
//
// Source: docs/роздріб/програма-каси.md «Журнал і діагностика»: every action goes to the journal of the
// cash desk on the server (source «Програма каси»); without the server the events accumulate in a local
// ring file of up to 10 MB and are sent in batches after reconnection. Passwords, the program key and
// authorization headers are never written.
package journal

import (
	"bufio"
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
)

// MaxBytes is the size of the ring: two halves of MaxBytes/2.
const MaxBytes = 10 << 20

// Batch is the maximum batch of the server method (pos_log.MAX_BATCH).
const Batch = 200

// Mask replaces a secret value.
const Mask = "••••"

// Event is one line of the journal; the field names are those of beeone_app.retail.pos_log.write.
type Event struct {
	Seq        int64  `json:"seq"`
	ClientTime string `json:"client_time"`
	SessionID  string `json:"session_id,omitempty"`
	Level      string `json:"level"`
	Event      string `json:"event"`
	Message    string `json:"message,omitempty"`
	Data       any    `json:"data,omitempty"`
	DurationMs int64  `json:"duration_ms,omitempty"`
}

var (
	secretKey  = regexp.MustCompile(`(?i)pass|pswd|pin$|^pin|token|secret|authorization|api[_-]?key|agent[-_]key|^key$|[-_]key$|session`)
	authHeader = regexp.MustCompile(`(?i)\b(Digest|Basic|Bearer)\s+[^\n]*`)
)

// MaskText removes authorization headers and the given secrets from a text.
func MaskText(text string, secrets ...string) string {
	text = authHeader.ReplaceAllString(text, "$1 "+Mask)
	for _, s := range secrets {
		if len(s) >= 4 { // a short password would mangle the text; keys are masked by name anyway
			text = strings.ReplaceAll(text, s, Mask)
		}
	}
	return text
}

// MaskValue returns a copy without secrets (keys like password/key/token/authorization, any nesting).
func MaskValue(v any, secrets ...string) any {
	switch x := v.(type) {
	case map[string]any:
		out := make(map[string]any, len(x))
		for k, val := range x {
			if secretKey.MatchString(k) {
				if val == nil || val == "" {
					out[k] = val
				} else {
					out[k] = Mask
				}
				continue
			}
			out[k] = MaskValue(val, secrets...)
		}
		return out
	case []any:
		out := make([]any, len(x))
		for i, val := range x {
			out[i] = MaskValue(val, secrets...)
		}
		return out
	case string:
		return MaskText(x, secrets...)
	default:
		// structs and typed maps: through JSON
		data, err := json.Marshal(v)
		if err != nil || len(data) == 0 || (data[0] != '{' && data[0] != '[') {
			return v
		}
		var generic any
		if json.Unmarshal(data, &generic) != nil {
			return v
		}
		return MaskValue(generic, secrets...)
	}
}

// Journal is the ring file plus the queue of events not yet delivered.
type Journal struct {
	dir     string
	session string
	// Secrets returns the current secret values to cut out of texts (key, password).
	Secrets func() []string
	// OnEvent is called after an event is written (event channel of the page).
	OnEvent func(Event)

	mu      sync.Mutex
	file    *os.File
	size    int64
	seq     int64
	sent    int64
	pending []Event
	pendLen int
	notify  chan struct{}
}

// Open opens the journal in dir, restoring the undelivered events.
func Open(dir, session string) (*Journal, error) {
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, err
	}
	j := &Journal{dir: dir, session: session, notify: make(chan struct{}, 1)}
	if data, err := os.ReadFile(j.cursorPath()); err == nil {
		j.sent, _ = strconv.ParseInt(strings.TrimSpace(string(data)), 10, 64)
	}
	for _, name := range []string{"journal.1.log", "journal.log"} {
		j.scan(filepath.Join(dir, name), func(e Event, size int) {
			if e.Seq > j.seq {
				j.seq = e.Seq
			}
			if e.Seq > j.sent {
				j.pending = append(j.pending, e)
				j.pendLen += size
			}
		})
	}
	f, err := os.OpenFile(j.path(), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
	if err != nil {
		return nil, err
	}
	info, _ := f.Stat()
	j.file, j.size = f, info.Size()
	return j, nil
}

func (j *Journal) path() string       { return filepath.Join(j.dir, "journal.log") }
func (j *Journal) cursorPath() string { return filepath.Join(j.dir, "journal.cursor") }

func (j *Journal) scan(path string, fn func(Event, int)) {
	f, err := os.Open(path)
	if err != nil {
		return
	}
	defer f.Close()
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 1<<20), 1<<20)
	for sc.Scan() {
		var e Event
		if json.Unmarshal(sc.Bytes(), &e) == nil && e.Seq > 0 {
			fn(e, len(sc.Bytes())+1)
		}
	}
}

// Notify is signalled after every new event (for the sender).
func (j *Journal) Notify() <-chan struct{} { return j.notify }

// Add writes an event, masking secrets.
func (j *Journal) Add(level, event, message string, data any, duration time.Duration) Event {
	var secrets []string
	if j.Secrets != nil {
		secrets = j.Secrets()
	}
	e := Event{Level: level, Event: event, Message: MaskText(message, secrets...), SessionID: j.session,
		ClientTime: time.Now().Format("2006-01-02 15:04:05.000000"), DurationMs: duration.Milliseconds()}
	if data != nil {
		e.Data = MaskValue(data, secrets...)
	}
	j.mu.Lock()
	j.seq++
	e.Seq = j.seq
	line, _ := json.Marshal(e)
	line = append(line, '\n')
	if j.size+int64(len(line)) > MaxBytes/2 {
		j.rotateLocked()
	}
	if j.file != nil {
		n, _ := j.file.Write(line)
		j.size += int64(n)
	}
	j.pending = append(j.pending, e)
	j.pendLen += len(line)
	for j.pendLen > MaxBytes && len(j.pending) > 0 {
		old, _ := json.Marshal(j.pending[0])
		j.pendLen -= len(old) + 1
		j.pending = j.pending[1:]
	}
	j.mu.Unlock()
	select {
	case j.notify <- struct{}{}:
	default:
	}
	if j.OnEvent != nil {
		j.OnEvent(e)
	}
	return e
}

// Info, Warn and Error are shortcuts of Add.
func (j *Journal) Info(event, message string, data any)  { j.Add("info", event, message, data, 0) }
func (j *Journal) Warn(event, message string, data any)  { j.Add("warning", event, message, data, 0) }
func (j *Journal) Error(event, message string, data any) { j.Add("error", event, message, data, 0) }

func (j *Journal) rotateLocked() {
	if j.file != nil {
		j.file.Close()
	}
	os.Rename(j.path(), filepath.Join(j.dir, "journal.1.log"))
	f, err := os.OpenFile(j.path(), os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0o600)
	if err != nil {
		j.file = nil
		return
	}
	j.file, j.size = f, 0
}

// Pending returns up to n undelivered events, the oldest first.
func (j *Journal) Pending(n int) []Event {
	j.mu.Lock()
	defer j.mu.Unlock()
	if n > len(j.pending) {
		n = len(j.pending)
	}
	return append([]Event(nil), j.pending[:n]...)
}

// PendingCount is the number of undelivered events.
func (j *Journal) PendingCount() int {
	j.mu.Lock()
	defer j.mu.Unlock()
	return len(j.pending)
}

// Ack marks the events up to seq as delivered.
func (j *Journal) Ack(seq int64) {
	j.mu.Lock()
	defer j.mu.Unlock()
	for len(j.pending) > 0 && j.pending[0].Seq <= seq {
		line, _ := json.Marshal(j.pending[0])
		j.pendLen -= len(line) + 1
		j.pending = j.pending[1:]
	}
	if seq > j.sent {
		j.sent = seq
		// atomic: a crash never leaves an empty cursor (that would resend the whole ring)
		tmp := j.cursorPath() + ".tmp"
		if os.WriteFile(tmp, []byte(strconv.FormatInt(seq, 10)), 0o600) == nil {
			os.Rename(tmp, j.cursorPath())
		}
	}
}

// Tail returns the last n lines of the local journal.
func (j *Journal) Tail(n int) []string {
	j.mu.Lock()
	defer j.mu.Unlock()
	var lines []string
	for _, name := range []string{"journal.1.log", "journal.log"} {
		f, err := os.Open(filepath.Join(j.dir, name))
		if err != nil {
			continue
		}
		sc := bufio.NewScanner(f)
		sc.Buffer(make([]byte, 1<<20), 1<<20)
		for sc.Scan() {
			lines = append(lines, sc.Text())
			if len(lines) > n {
				lines = lines[1:]
			}
		}
		f.Close()
	}
	return lines
}

// Close closes the file.
func (j *Journal) Close() {
	j.mu.Lock()
	defer j.mu.Unlock()
	if j.file != nil {
		j.file.Close()
		j.file = nil
	}
}
