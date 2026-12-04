// Package medoctest is a fake M.E.Doc COM backend that records every call.
package medoctest

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"beeone_app/medoc-connector/internal/medoc"
)

// Fake records calls as strings like
//
//	App.OpenOrCreateByExDocID(J1201016,0,2026-07-01,<missing>,D1,0)
//	RS[TAB1].Fields.Item(TAB1_A1).Value=i4:1
//
// FailOn makes the call with exactly that text fail with the given error
// (after it is recorded); FailOnce does so only for the first such call. Fields restricts the known fields per data set
// (nil entry → every field exists).
//
// v1.1: Types gives FieldInfos' type per field name; Reject makes a value put
// of the listed kinds fail (a field that does not accept a number etc.);
// PacketCodes are the results of Packet.Add per child id; SignXML and
// Template are what GetDocSign / GetTemplate return; Org is SeekOrg's result.
//
// v1.2: Rows are the records of a data set ("" body, "TAB1", …, ReestrName
// for GetPrimaryReestr) walked by First/Next/EOF/Values; CharCode is
// Doc.CharCode; AppendixCodes are AddAppendix results per file name and
// Appended records each attached file (path and content read at call time).
type Fake struct {
	mu          sync.Mutex
	Calls       []string
	FailOn      map[string]error
	FailOnce    map[string]error
	Fields      map[string][]string
	NotFound    bool // factory fails with medoc.ErrNotFound
	Version     string
	Edrpou      string
	Dept        string
	SendResult  int
	SendStatus  int
	DocStatus   int
	Types       map[string]string
	Reject      map[string][]medoc.Kind
	PacketCodes map[string]int
	SignXML     string
	Template    string
	Org         int

	Rows          map[string][]medoc.Record
	CharCode      string
	AppendixCodes map[string]int
	Appended      []Appended

	live int // objects not yet released
}

// ReestrName is the data set name of GetPrimaryReestr in Rows / Fields / calls.
const ReestrName = "REESTR"

// Appended is one AddAppendix call.
type Appended struct {
	Path string
	Data []byte
	Err  error // reading the file failed
}

// New returns a fake with sensible defaults.
func New() *Fake {
	return &Fake{FailOn: map[string]error{}, FailOnce: map[string]error{}, Version: "11.02.999", Edrpou: "12345678", SendStatus: 0, DocStatus: 2, SendResult: 1,
		Org: 7, SignXML: "PERFQ0xBUj4=", Template: "<TEMPLATE/>"}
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
	return a.f.Org, a.f.rec(fmt.Sprintf("App.SeekOrg(%s,%s)", edrpou, dept))
}
func (a *app) OpenOrCreateByExDocID(blank string, periodType int, period time.Time, id string) (medoc.Doc, error) {
	if err := a.f.rec(fmt.Sprintf("App.OpenOrCreateByExDocID(%s,%d,%s,<missing>,%s,0)", blank, periodType, period.Format("2006-01-02"), id)); err != nil {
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
func (a *app) GetPrimaryDocs() (medoc.PrimaryDocs, error) {
	if err := a.f.rec("App.GetPrimaryDocs()"); err != nil {
		return nil, err
	}
	a.f.inc()
	return &primary{a.f}, nil
}
func (a *app) GetPacketDoc() (medoc.PacketDoc, error) {
	if err := a.f.rec("App.GetPacketDoc()"); err != nil {
		return nil, err
	}
	a.f.inc()
	return &packet{a.f}, nil
}
func (a *app) GetDocSigning() (medoc.DocSigning, error) {
	if err := a.f.rec("App.GetDocSigning()"); err != nil {
		return nil, err
	}
	a.f.inc()
	return &signing{a.f}, nil
}
func (a *app) OpenDocumentByCode(code int) (medoc.Doc, error) {
	if err := a.f.rec(fmt.Sprintf("App.OpenDocumentByCode(%d)", code)); err != nil {
		return nil, err
	}
	a.f.inc()
	return &doc{a.f}, nil
}
func (a *app) OpenDocumentByExDocID(id string) (medoc.Doc, error) {
	if err := a.f.rec("App.OpenDocumentByExDocID(" + id + ")"); err != nil {
		return nil, err
	}
	a.f.inc()
	return &doc{a.f}, nil
}
func (a *app) Release() { a.f.dec() }

type primary struct{ f *Fake }

func (p *primary) OpenOrCreateDocument(org int, blank, number string, date time.Time, id string) (medoc.Doc, error) {
	num, dt := "<missing>", "<missing>"
	if number != "" {
		num = number
	}
	if !date.IsZero() {
		dt = date.Format("2006-01-02")
	}
	if err := p.f.rec(fmt.Sprintf("PD.OpenOrCreateDocument(%d,%s,%s,%s,%s,0)", org, blank, num, dt, id)); err != nil {
		return nil, err
	}
	p.f.inc()
	return &doc{p.f}, nil
}
func (p *primary) GetTemplate(kind int, blank string) (string, error) {
	return p.f.Template, p.f.rec(fmt.Sprintf("PD.GetTemplate(%d,%s)", kind, blank))
}
func (p *primary) GetPrimaryReestr(docType, move int, from, to time.Time) (medoc.Recordset, error) {
	if err := p.f.rec(fmt.Sprintf("PD.GetPrimaryReestr(%d,%d,%s,%s)", docType, move, from.Format("2006-01-02"), to.Format("2006-01-02"))); err != nil {
		return nil, err
	}
	p.f.inc()
	return &rs{f: p.f, name: ReestrName}, nil
}
func (p *primary) AddAppendix(path, id string, flag int) (int, error) {
	data, rerr := os.ReadFile(path)
	p.f.mu.Lock()
	p.f.Appended = append(p.f.Appended, Appended{Path: path, Data: data, Err: rerr})
	p.f.mu.Unlock()
	base := filepath.Base(path)
	return p.f.AppendixCodes[base], p.f.rec(fmt.Sprintf("PD.AddAppendix(%s,%s,%d)", base, id, flag))
}
func (p *primary) Release() { p.f.dec() }

type packet struct{ f *Fake }

func (p *packet) Add(parent, id string) (int, error) {
	return p.f.PacketCodes[id], p.f.rec("Packet.Add(" + parent + "," + id + ")")
}
func (p *packet) Release() { p.f.dec() }

type signing struct{ f *Fake }

func (s *signing) GetDocSign(mode int, id string, flag int) (string, error) {
	return s.f.SignXML, s.f.rec(fmt.Sprintf("Signing.GetDocSign(%d,%s,%d)", mode, id, flag))
}
func (s *signing) Release() { s.f.dec() }

type doc struct{ f *Fake }

func (d *doc) DisableScripts() error { return d.f.rec("Doc.DisableScripts()") }
func (d *doc) EnableScripts() error  { return d.f.rec("Doc.EnableScripts()") }
func (d *doc) DataSet(name string) (medoc.Recordset, error) {
	if err := d.f.rec("Doc.DataSets(" + name + ")"); err != nil {
		return nil, err
	}
	d.f.inc()
	return &rs{f: d.f, name: name}, nil
}
func (d *doc) Save(mode int) error { return d.f.rec(fmt.Sprintf("Doc.Save(%d)", mode)) }
func (d *doc) Close() error        { return d.f.rec("Doc.Close()") }
func (d *doc) Release()            { d.f.dec() }
func (d *doc) CharCode() (string, error) {
	return d.f.CharCode, d.f.rec("Doc.CharCode")
}

type rs struct {
	f    *Fake
	name string
	pos  int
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
	err := r.f.rec(fmt.Sprintf("%sFields.Item(%s).Value=%s", r.p(), n, v))
	for _, k := range r.f.Reject[n] {
		if k == v.Kind && err == nil {
			err = errors.New("'" + v.String() + "' is not a valid value for field " + n)
		}
	}
	return err
}
func (r *rs) FieldNames() ([]string, error) {
	if err := r.f.rec(r.p() + "Fields"); err != nil {
		return nil, err
	}
	return append([]string{}, r.f.Fields[r.name]...), nil
}
func (r *rs) FieldInfos() ([]medoc.FieldInfo, error) {
	if err := r.f.rec(r.p() + "Fields"); err != nil {
		return nil, err
	}
	out := []medoc.FieldInfo{}
	for _, n := range r.f.Fields[r.name] {
		out = append(out, medoc.FieldInfo{Name: n, Type: r.f.Types[n]})
	}
	return out, nil
}

func (r *rs) First() error { r.pos = 0; return r.f.rec(r.p() + "First()") }
func (r *rs) Next() error  { r.pos++; return r.f.rec(r.p() + "Next()") }
func (r *rs) EOF() (bool, error) {
	r.f.mu.Lock()
	n := len(r.f.Rows[r.name])
	r.f.mu.Unlock()
	return r.pos >= n, r.f.rec(r.p() + "EOF")
}
func (r *rs) Values() (medoc.Record, error) {
	if err := r.f.rec(r.p() + "Values"); err != nil {
		return nil, err
	}
	r.f.mu.Lock()
	defer r.f.mu.Unlock()
	rows := r.f.Rows[r.name]
	if r.pos >= len(rows) {
		// Like a real data set without a current record: every field null.
		out := medoc.Record{}
		for _, n := range r.f.Fields[r.name] {
			out = append(out, medoc.RecField{Name: n})
		}
		return out, nil
	}
	return append(medoc.Record{}, rows[r.pos]...), nil
}

type sender struct{ f *Fake }

func (s *sender) Add(id string) error { return s.f.rec("Sender.Add(" + id + ")") }
func (s *sender) Send(mode int) (int, error) {
	return s.f.SendResult, s.f.rec(fmt.Sprintf("Sender.Send(%d)", mode))
}
func (s *sender) Release() { s.f.dec() }
