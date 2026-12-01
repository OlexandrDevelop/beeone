// Package medoctest is a fake M.E.Doc COM backend that records every call.
package medoctest

import (
	"errors"
	"fmt"
	"strings"
	"sync"
	"time"

	"hivefirm/medoc-connector/internal/medoc"
)

// Fake records calls as strings like
//
//	App.OpenOrCreateByExDocID(J1201016,0,2026-07-01,<missing>,D1,0)
//	RS[TAB1].Fields.Item(TAB1_A1).Value=i4:1
//
// FailOn makes the call with exactly that text fail with the given error
// (after it is recorded); FailOnce does so only for the first such call. Fields restricts the known fields per data set
// (nil entry → every field exists).
type Fake struct {
	mu         sync.Mutex
	Calls      []string
	FailOn     map[string]error
	FailOnce   map[string]error
	Fields     map[string][]string
	NotFound   bool // factory fails with medoc.ErrNotFound
	Version    string
	Edrpou     string
	Dept       string
	SendResult int
	SendStatus int
	DocStatus  int
	live       int // objects not yet released
}

// New returns a fake with sensible defaults.
func New() *Fake {
	return &Fake{FailOn: map[string]error{}, FailOnce: map[string]error{}, Version: "11.02.999", Edrpou: "12345678", SendStatus: 0, DocStatus: 2, SendResult: 1}
}

// Factory implements medoc.Factory.
func (f *Fake) Factory() (medoc.App, error) {
	if f.NotFound {
		return nil, fmt.Errorf("CreateObject: %w", medoc.ErrNotFound)
	}
	if err := f.rec("CreateObject(MEDOC.ZApplication)"); err != nil {
		return nil, err
	}
	f.inc()
	return &app{f}, nil
}

// Live returns the number of unreleased objects.
func (f *Fake) Live() int { f.mu.Lock(); defer f.mu.Unlock(); return f.live }

// Log returns a copy of the recorded calls.
func (f *Fake) Log() []string {
	f.mu.Lock()
	defer f.mu.Unlock()
	return append([]string(nil), f.Calls...)
}

// Reset clears recorded calls.
func (f *Fake) Reset() { f.mu.Lock(); f.Calls = nil; f.mu.Unlock() }

func (f *Fake) inc() { f.mu.Lock(); f.live++; f.mu.Unlock() }
func (f *Fake) dec() { f.mu.Lock(); f.live--; f.mu.Unlock() }

func (f *Fake) rec(call string) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.Calls = append(f.Calls, call)
	if err, ok := f.FailOn[call]; ok {
		return err
	}
	if err, ok := f.FailOnce[call]; ok {
		delete(f.FailOnce, call)
		return err
	}
	return nil
}

// ComErr imitates an exception raised by M.E.Doc.
func ComErr(text string) error { return errors.New(text) }

type app struct{ f *Fake }

func (a *app) GetPrgVersion() (string, error) {
	return a.f.Version, a.f.rec("App.GetPrgVersion()")
}
func (a *app) GetCurrEdrpou() (string, error) {
	return a.f.Edrpou, a.f.rec("App.GetCurrEdrpou()")
}
func (a *app) GetCurrDept() (string, error) { return a.f.Dept, a.f.rec("App.GetCurrDept()") }
func (a *app) SeekOrg(edrpou, dept string) (int, error) {
	return 7, a.f.rec(fmt.Sprintf("App.SeekOrg(%s,%s)", edrpou, dept))
}
func (a *app) OpenOrCreateByExDocID(blank string, period time.Time, id string) (medoc.Doc, error) {
	if err := a.f.rec(fmt.Sprintf("App.OpenOrCreateByExDocID(%s,0,%s,<missing>,%s,0)", blank, period.Format("2006-01-02"), id)); err != nil {
		return nil, err
	}
	a.f.inc()
	return &doc{a.f}, nil
}
func (a *app) GetDocStatus(id string) (int, error) {
	return a.f.DocStatus, a.f.rec("App.GetDocStatus(" + id + ")")
}
func (a *app) GetSendSTTByExDocID(id string) (int, error) {
	return a.f.SendStatus, a.f.rec("App.GetSendSTTByExDocID(" + id + ")")
}
func (a *app) ShowDocument(id string) error { return a.f.rec("App.ShowDocument(" + id + ")") }
func (a *app) MoveToTrash(id string) error  { return a.f.rec("App.MoveToTrash(" + id + ")") }
func (a *app) GetDocSender() (medoc.Sender, error) {
	if err := a.f.rec("App.GetDocSender()"); err != nil {
		return nil, err
	}
	a.f.inc()
	return &sender{a.f}, nil
}
func (a *app) Release() { a.f.dec() }

type doc struct{ f *Fake }

func (d *doc) DisableScripts() error { return d.f.rec("Doc.DisableScripts()") }
func (d *doc) EnableScripts() error  { return d.f.rec("Doc.EnableScripts()") }
func (d *doc) DataSet(name string) (medoc.Recordset, error) {
	if err := d.f.rec("Doc.DataSets(" + name + ")"); err != nil {
		return nil, err
	}
	d.f.inc()
	return &rs{d.f, name}, nil
}
func (d *doc) Save(mode int) error { return d.f.rec(fmt.Sprintf("Doc.Save(%d)", mode)) }
func (d *doc) Close() error        { return d.f.rec("Doc.Close()") }
func (d *doc) Release()            { d.f.dec() }

type rs struct {
	f    *Fake
	name string
}

func (r *rs) p() string     { return "RS[" + r.name + "]." }
func (r *rs) Edit() error   { return r.f.rec(r.p() + "Edit()") }
func (r *rs) Append() error { return r.f.rec(r.p() + "Append()") }
func (r *rs) Post() error   { return r.f.rec(r.p() + "Post()") }
func (r *rs) Release()      { r.f.dec() }
func (r *rs) SetField(n string, v medoc.Value) error {
	if known, ok := r.f.Fields[r.name]; ok && known != nil {
		found := false
		for _, k := range known {
			if strings.EqualFold(k, n) {
				found = true
			}
		}
		if !found {
			_ = r.f.rec(r.p() + "Fields.Item(" + n + ")!")
			return &medoc.FieldNotFoundError{Field: n, Err: errors.New("Field '" + n + "' not found")}
		}
	}
	return r.f.rec(fmt.Sprintf("%sFields.Item(%s).Value=%s", r.p(), n, v))
}
func (r *rs) FieldNames() ([]string, error) {
	if err := r.f.rec(r.p() + "Fields"); err != nil {
		return nil, err
	}
	return append([]string{}, r.f.Fields[r.name]...), nil
}

type sender struct{ f *Fake }

func (s *sender) Add(id string) error { return s.f.rec("Sender.Add(" + id + ")") }
func (s *sender) Send(mode int) (int, error) {
	return s.f.SendResult, s.f.rec(fmt.Sprintf("Sender.Send(%d)", mode))
}
func (s *sender) Release() { s.f.dec() }
