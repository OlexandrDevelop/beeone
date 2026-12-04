package medoc

import (
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"log"
	"strings"
	"time"
)

// Step is one entry of "steps": the header (dataset "") or a table.
type Step struct {
	Dataset string `json:"dataset"`
	Rows    []Row  `json:"rows"`
}

// Document kinds (v1.1).
const (
	KindReport  = "report"  // regulated report, tax invoice, adjustment: OpenOrCreateByExDocID
	KindPrimary = "primary" // primary document: GetPrimaryDocs().OpenOrCreateDocument
)

// periodTypes is ZPeriodTypEnum: month, quarter, half-year, 9 months, year.
var periodTypes = map[int]bool{0: true, 10: true, 20: true, 25: true, 30: true}

// PushDoc is one document of POST /v1/push.
type PushDoc struct {
	ID     string `json:"id"`
	Blank  string `json:"blank"`
	Period string `json:"period"`
	Steps  []Step `json:"steps"`

	// v1.1
	Kind       string `json:"kind"`        // "" = report
	PeriodType int    `json:"period_type"` // ZPeriodTypEnum (report only)
	Parent     string `json:"parent"`      // ExDocID of the packet's main document
	Number     string `json:"number"`      // primary only
	Date       string `json:"date"`        // primary only

	// v1.2: files attached after Close (primary only).
	Attachments []Attachment `json:"attachments"`

	period time.Time
	date   time.Time
}

// docTarget is what opens the document: kind, blank, period(+type), number/date.
type docTarget struct {
	kind       string
	periodType int
	period     time.Time
	number     string
	date       time.Time
}

func (d *PushDoc) target() docTarget {
	return docTarget{kind: d.Kind, periodType: d.PeriodType, period: d.period, number: d.Number, date: d.date}
}

// validateTarget checks kind/period/period_type/number/date of a document
// (what is the subject of messages, e.g. "Документ X: ").
func validateTarget(what string, kind *string, period string, periodType int, number, date string) (p, dt time.Time, e *Error) {
	switch *kind {
	case "":
		*kind = KindReport
	case KindReport, KindPrimary:
	default:
		return p, dt, Errf(CodeBadRequest, "%skind має бути \"report\" або \"primary\"", what)
	}
	if !periodTypes[periodType] {
		return p, dt, Errf(CodeBadRequest, "%speriod_type має бути 0, 10, 20, 25 або 30", what)
	}
	if *kind == KindReport {
		if number != "" || date != "" {
			return p, dt, Errf(CodeBadRequest, "%snumber і date задаються лише для kind \"primary\"", what)
		}
		t, err := ParseDate(period)
		if err != nil {
			return p, dt, Errf(CodeBadRequest, "%speriod — %v", what, err)
		}
		return t, dt, nil
	}
	if periodType != 0 {
		return p, dt, Errf(CodeBadRequest, "%sдля первинного документа period_type завжди 0", what)
	}
	if strings.TrimSpace(period) != "" {
		t, err := ParseDate(period)
		if err != nil {
			return p, dt, Errf(CodeBadRequest, "%speriod — %v", what, err)
		}
		p = t
	}
	if strings.TrimSpace(date) != "" {
		t, err := ParseDate(date)
		if err != nil {
			return p, dt, Errf(CodeBadRequest, "%sdate — %v", what, err)
		}
		dt = t
	}
	return p, dt, nil
}

// PushRequest is the body of POST /v1/push.
type PushRequest struct {
	Edrpou string    `json:"edrpou"`
	Dept   string    `json:"dept"`
	Docs   []PushDoc `json:"docs"`
	Send   int       `json:"send"`
	Open   bool      `json:"open"`
}

// Validate checks the request and parses periods.
func (r *PushRequest) Validate() *Error {
	if len(r.Docs) == 0 {
		return Errf(CodeBadRequest, "Немає документів для передачі (docs порожній)")
	}
	if r.Send < 0 || r.Send > 2 {
		return Errf(CodeBadRequest, "send має бути 0, 1 або 2")
	}
	seen := map[string]bool{}
	for i := range r.Docs {
		d := &r.Docs[i]
		if strings.TrimSpace(d.ID) == "" {
			return Errf(CodeBadRequest, "Документ №%d: немає id", i+1)
		}
		if seen[d.ID] {
			return Errf(CodeBadRequest, "Документ %s повторюється", d.ID)
		}
		seen[d.ID] = true
		if strings.TrimSpace(d.Blank) == "" {
			return Errf(CodeBadRequest, "Документ %s: немає blank", d.ID)
		}
		p, dt, e := validateTarget("Документ "+d.ID+": ", &d.Kind, d.Period, d.PeriodType, d.Number, d.Date)
		if e != nil {
			return e
		}
		d.period, d.date = p, dt
		if e := validateAttachments("Документ "+d.ID+": ", d.Kind, d.Attachments); e != nil {
			return e
		}
		if d.Parent != "" {
			if d.Parent == d.ID {
				return Errf(CodeBadRequest, "Документ %s: parent не може бути самим документом", d.ID)
			}
			for _, later := range r.Docs[i+1:] {
				if later.ID == d.Parent {
					return Errf(CodeBadRequest, "Документ %s: головний документ %s має йти в docs перед додатком", d.ID, d.Parent)
				}
			}
		}
	}
	return nil
}

// needsOrg reports whether any document is primary (needs SeekOrg).
func (r *PushRequest) needsOrg() bool {
	for _, d := range r.Docs {
		if d.Kind == KindPrimary {
			return true
		}
	}
	return false
}

// DocResult is one element of "results".
type DocResult struct {
	ID         string   `json:"id"`
	OK         bool     `json:"ok"`
	Warnings   []string `json:"warnings,omitempty"`
	SendStatus *int     `json:"send_status,omitempty"`
	DocStatus  *int     `json:"doc_status,omitempty"`
	Error      string   `json:"error,omitempty"`
	Message    string   `json:"message,omitempty"`
}

// ErrorBody is an embedded {"error","message"} pair.
type ErrorBody struct {
	Error   string `json:"error"`
	Message string `json:"message"`
}

// PushResult is the answer of POST /v1/push (without "ok").
type PushResult struct {
	Results []DocResult `json:"results"`
	// Sent is the number of documents handed to Sender (0 when send == 0).
	Sent int `json:"sent"`
	// SendResult is the value returned by Sender.Send (extension).
	SendResult *int `json:"send_result,omitempty"`
	// SendError is set when GetDocSender/Add/Send failed (extension).
	SendError *ErrorBody `json:"send_error,omitempty"`
}

// Logger receives diagnostics (COM errors etc.). May be nil.
type Logger = *log.Logger

// detailer is implemented by COM errors (HRESULT, source, description).
type detailer interface{ Detail() string }

func logf(l Logger, format string, a ...any) {
	if l == nil {
		return
	}
	for i, v := range a {
		if err, ok := v.(error); ok {
			var d detailer
			if errors.As(err, &d) {
				a[i] = err.Error() + " [" + d.Detail() + "]"
			}
		}
	}
	l.Printf(format, a...)
}

func normEdrpou(s string) string {
	s = strings.TrimSpace(s)
	t := strings.TrimLeft(s, "0")
	if t == "" && s != "" {
		return "0"
	}
	return t
}

func normDept(s string) string {
	s = strings.TrimSpace(s)
	if s == "0" {
		return ""
	}
	return s
}

func showDept(s string) string {
	if strings.TrimSpace(s) == "" {
		return "—"
	}
	return s
}

// CheckFirm implements step 2: the company open in M.E.Doc must match.
// Returns App.SeekOrg(edrpou, dept) (0 when edrpou is empty: nothing checked).
func CheckFirm(app App, edrpou, dept string, l Logger) (int, *Error) {
	if strings.TrimSpace(edrpou) == "" {
		return 0, nil
	}
	cur, err := app.GetCurrEdrpou()
	if err != nil {
		logf(l, "COM GetCurrEdrpou: %v", err)
		return 0, FromErr(err)
	}
	curDept, err := app.GetCurrDept()
	if err != nil {
		logf(l, "COM GetCurrDept: %v", err)
		return 0, FromErr(err)
	}
	if normEdrpou(cur) != normEdrpou(edrpou) || normDept(curDept) != normDept(dept) {
		return 0, Errf(CodeFirmMismatch,
			"Підприємство відкрите в M.E.Doc (ЄДРПОУ %s, філія %s) не відповідає вибраному в HiveFirm (ЄДРПОУ %s, філія %s)",
			strings.TrimSpace(cur), showDept(curDept), strings.TrimSpace(edrpou), showDept(dept))
	}
	org, err := app.SeekOrg(edrpou, dept)
	if err != nil {
		logf(l, "COM SeekOrg: %v", err)
		return 0, FromErr(err)
	}
	logf(l, "SeekOrg(%s, %q) = %d", edrpou, dept, org)
	return org, nil
}

// resolveOrg returns orgId for primary documents: CheckFirm when edrpou is
// given, otherwise SeekOrg of the company open in M.E.Doc. 0 → firm_mismatch.
func resolveOrg(app App, edrpou, dept string, l Logger) (int, *Error) {
	if strings.TrimSpace(edrpou) != "" {
		org, e := CheckFirm(app, edrpou, dept, l)
		if e != nil {
			return 0, e
		}
		if org == 0 {
			return 0, orgNotFound(edrpou, dept)
		}
		return org, nil
	}
	cur, err := app.GetCurrEdrpou()
	if err != nil {
		logf(l, "COM GetCurrEdrpou: %v", err)
		return 0, FromErr(err)
	}
	curDept, err := app.GetCurrDept()
	if err != nil {
		logf(l, "COM GetCurrDept: %v", err)
		return 0, FromErr(err)
	}
	cur, curDept = strings.TrimSpace(cur), strings.TrimSpace(curDept)
	org, err := app.SeekOrg(cur, curDept)
	if err != nil {
		logf(l, "COM SeekOrg: %v", err)
		return 0, FromErr(err)
	}
	logf(l, "SeekOrg(%s, %q) = %d", cur, curDept, org)
	if org == 0 {
		return 0, orgNotFound(cur, curDept)
	}
	return org, nil
}

func orgNotFound(edrpou, dept string) *Error {
	return Errf(CodeFirmMismatch, "Підприємство (ЄДРПОУ %s, філія %s) не знайдено в M.E.Doc (SeekOrg повернув 0)",
		strings.TrimSpace(edrpou), showDept(dept))
}

// openDoc opens or creates the document: OpenOrCreateByExDocID for reports,
// GetPrimaryDocs().OpenOrCreateDocument for primary documents.
func openDoc(app App, s *session, blank, id string, t docTarget) (Doc, error) {
	if t.kind != KindPrimary {
		return app.OpenOrCreateByExDocID(blank, t.periodType, t.period, id)
	}
	pd, err := s.primaryDocs(app)
	if err != nil {
		return nil, err
	}
	return pd.OpenOrCreateDocument(s.org, blank, t.number, t.date, id)
}

// session holds per-request COM objects created on demand.
type session struct {
	org    int
	pd     PrimaryDocs
	packet PacketDoc
}

func (s *session) primaryDocs(app App) (PrimaryDocs, error) {
	if s.pd == nil {
		pd, err := app.GetPrimaryDocs()
		if err != nil {
			return nil, err
		}
		s.pd = pd
	}
	return s.pd, nil
}

func (s *session) packetDoc(app App) (PacketDoc, error) {
	if s.packet == nil {
		p, err := app.GetPacketDoc()
		if err != nil {
			return nil, err
		}
		s.packet = p
	}
	return s.packet, nil
}

func (s *session) release() {
	if s.pd != nil {
		s.pd.Release()
		s.pd = nil
	}
	if s.packet != nil {
		s.packet.Release()
		s.packet = nil
	}
}

// packetMessages are the non-zero codes of packetDoc.Add.
var packetMessages = map[int]string{
	1: "головний документ не є батьківським",
	2: "додаток не визначений для пакету",
	3: "додаток не може бути доданий",
}

// addToPacket runs packet.Add(parent, id); problems become warnings.
func addToPacket(app App, s *session, parent, id string, l Logger) []string {
	p, err := s.packetDoc(app)
	if err != nil {
		logf(l, "GetPacketDoc: %v", err)
		return []string{"Не вдалося додати до пакета " + parent + ": " + err.Error()}
	}
	code, err := p.Add(parent, id)
	if err != nil {
		logf(l, "packet.Add(%s, %s): %v", parent, id, err)
		return []string{"Не вдалося додати до пакета " + parent + ": " + err.Error()}
	}
	if code == 0 {
		return nil
	}
	logf(l, "packet.Add(%s, %s) = %d", parent, id, code)
	msg, ok := packetMessages[code]
	if !ok {
		msg = "невідомий код"
	}
	return []string{fmt.Sprintf("Пакет %s: %s (код %d)", parent, msg, code)}
}

// errLicence marks a DisableScripts failure inside pushDoc.
type errLicence struct{ err error }

func (e errLicence) Error() string { return e.err.Error() }

// Push runs the «Медова стиковка» sequence for every document (request must be validated).
// A non-nil *Error means the whole transfer failed (firm_mismatch, licence,
// …); the partial result is still returned.
func Push(app App, req *PushRequest, l Logger) (*PushResult, *Error) {
	res := &PushResult{Results: []DocResult{}}
	s := &session{}
	defer s.release()
	if req.needsOrg() {
		org, e := resolveOrg(app, req.Edrpou, req.Dept, l)
		if e != nil {
			return res, e
		}
		s.org = org
	} else if _, e := CheckFirm(app, req.Edrpou, req.Dept, l); e != nil {
		return res, e
	}
	var pushed []int // indexes into res.Results
	for i := range req.Docs {
		d := &req.Docs[i]
		warnings, err := pushDoc(app, s, d, l)
		var lic errLicence
		if errors.As(err, &lic) {
			logf(l, "doc %s: licence: %v", d.ID, lic.err)
			msg := lic.err.Error()
			res.Results = append(res.Results, DocResult{ID: d.ID, OK: false, Error: CodeLicence, Message: msg})
			return res, &Error{Code: CodeLicence, Message: msg}
		}
		if err != nil {
			pe := FromErr(err)
			logf(l, "doc %s: %v", d.ID, err)
			res.Results = append(res.Results, DocResult{ID: d.ID, OK: false, Error: pe.Code, Message: pe.Message, Warnings: warnings})
			continue
		}
		if d.Parent != "" {
			warnings = append(warnings, addToPacket(app, s, d.Parent, d.ID, l)...)
		}
		warnings = append(warnings, addAttachments(app, s, d, l)...)
		res.Results = append(res.Results, DocResult{ID: d.ID, OK: true, Warnings: warnings})
		pushed = append(pushed, len(res.Results)-1)
	}

	if (req.Send == 1 || req.Send == 2) && len(pushed) > 0 {
		mode := 1 // ДПС
		if req.Send == 2 {
			mode = 0 // контрагенту
		}
		n, err := sendDocs(app, res, pushed, mode)
		if err != nil {
			pe := FromErr(err)
			logf(l, "send: %v", err)
			res.SendError = &ErrorBody{Error: pe.Code, Message: pe.Message}
		} else {
			res.Sent = len(pushed)
			res.SendResult = &n
		}
	}

	for _, i := range pushed {
		r := &res.Results[i]
		if st, err := app.GetSendSTTByExDocID(r.ID); err == nil {
			r.SendStatus = &st
		} else {
			logf(l, "GetSendSTTByExDocID(%s): %v", r.ID, err)
		}
		if st, err := app.GetDocStatus(r.ID); err == nil {
			r.DocStatus = &st
		} else {
			logf(l, "GetDocStatus(%s): %v", r.ID, err)
		}
	}

	if req.Open {
		for _, i := range pushed {
			r := &res.Results[i]
			if err := app.ShowDocument(r.ID); err != nil {
				logf(l, "ShowDocument(%s): %v", r.ID, err)
				r.Warnings = append(r.Warnings, "Не вдалося відкрити документ у M.E.Doc: "+err.Error())
			}
		}
	}
	return res, nil
}

func sendDocs(app App, res *PushResult, pushed []int, mode int) (int, error) {
	s, err := app.GetDocSender()
	if err != nil {
		return 0, err
	}
	defer s.Release()
	for _, i := range pushed {
		if err := s.Add(res.Results[i].ID); err != nil {
			return 0, err
		}
	}
	return s.Send(mode)
}

// pushDoc transfers one document. Returns warnings (missing fields) and an
// error; errLicence when DisableScripts failed.
func pushDoc(app App, s *session, d *PushDoc, l Logger) (warnings []string, err error) {
	doc, err := openDoc(app, s, d.Blank, d.ID, d.target())
	if err != nil {
		trash(app, d.ID, l)
		return nil, err
	}
	defer doc.Release()

	if err := doc.DisableScripts(); err != nil {
		return nil, errLicence{err}
	}

	fail := func(err error) ([]string, error) {
		trash(app, d.ID, l)
		return warnings, err
	}
	for _, st := range d.Steps {
		w, err := fillStep(doc, st)
		warnings = append(warnings, w...)
		if err != nil {
			return fail(err)
		}
	}
	if err := doc.EnableScripts(); err != nil {
		return fail(err)
	}
	if err := doc.Save(1); err != nil {
		return fail(err)
	}
	if err := doc.Close(); err != nil {
		return fail(err)
	}
	return warnings, nil
}

func trash(app App, id string, l Logger) {
	if err := app.MoveToTrash(id); err != nil {
		logf(l, "MoveToTrash(%s): %v", id, err)
	}
}

func setFields(rs Recordset, row Row) (warnings []string, err error) {
	for _, f := range row {
		if err := rs.SetField(f.Name, f.Value); err != nil {
			var nf *FieldNotFoundError
			if errors.As(err, &nf) {
				warnings = append(warnings, nf.Error())
				continue
			}
			return warnings, fmt.Errorf("%s: %w", f.Name, err)
		}
	}
	return warnings, nil
}

func fillStep(doc Doc, st Step) (warnings []string, err error) {
	rs, err := doc.DataSet(st.Dataset)
	if err != nil {
		return nil, err
	}
	defer rs.Release()

	if st.Dataset == "" {
		// Header: Edit; Append; Post; fields; Post.
		for _, call := range []func() error{rs.Edit, rs.Append, rs.Post} {
			if err := call(); err != nil {
				return nil, err
			}
		}
		for _, row := range st.Rows {
			w, err := setFields(rs, row)
			warnings = append(warnings, w...)
			if err != nil {
				return warnings, err
			}
			if err := rs.Post(); err != nil {
				return warnings, err
			}
		}
		return warnings, nil
	}

	// Table: per row Edit; fields; Post; Append unless last.
	for i, row := range st.Rows {
		if err := rs.Edit(); err != nil {
			return warnings, err
		}
		w, err := setFields(rs, row)
		warnings = append(warnings, w...)
		if err != nil {
			return warnings, err
		}
		if err := rs.Post(); err != nil {
			return warnings, err
		}
		if i < len(st.Rows)-1 {
			if err := rs.Append(); err != nil {
				return warnings, err
			}
		}
	}
	return warnings, nil
}

// DocStatus is one value of /v1/status "statuses".
type DocStatus struct {
	SendStatus int `json:"send_status"`
	DocStatus  int `json:"doc_status"`
}

// Statuses implements /v1/status: nil for documents that raised an exception.
func Statuses(app App, ids []string, l Logger) map[string]*DocStatus {
	out := make(map[string]*DocStatus, len(ids))
	for _, id := range ids {
		send, err := app.GetSendSTTByExDocID(id)
		if err != nil {
			logf(l, "GetSendSTTByExDocID(%s): %v", id, err)
			out[id] = nil
			continue
		}
		ds, err := app.GetDocStatus(id)
		if err != nil {
			logf(l, "GetDocStatus(%s): %v", id, err)
			out[id] = nil
			continue
		}
		out[id] = &DocStatus{SendStatus: send, DocStatus: ds}
	}
	return out
}

// FieldsRequest is the body of POST /v1/fields.
type FieldsRequest struct {
	Blank      string   `json:"blank"`
	Period     string   `json:"period"`
	PeriodType int      `json:"period_type"`
	Datasets   []string `json:"datasets"`
}

// TempIDPrefix starts temporary ExDocIDs used by /v1/fields.
const TempIDPrefix = "hivefirm-fields-"

// NewTempID is replaceable in tests.
var NewTempID = func() string {
	b := make([]byte, 8)
	_, _ = rand.Read(b)
	return TempIDPrefix + hex.EncodeToString(b)
}

// Fields implements /v1/fields: opens a document with a temporary ExDocID,
// lists the fields of the requested data sets, closes it and moves it to trash.
func Fields(app App, req *FieldsRequest, l Logger) (map[string][]string, *Error) {
	if strings.TrimSpace(req.Blank) == "" {
		return nil, Errf(CodeBadRequest, "Немає blank")
	}
	period, err := ParseDate(req.Period)
	if err != nil {
		return nil, Errf(CodeBadRequest, "period — %v", err)
	}
	if !periodTypes[req.PeriodType] {
		return nil, Errf(CodeBadRequest, "period_type має бути 0, 10, 20, 25 або 30")
	}
	sets := req.Datasets
	if len(sets) == 0 {
		sets = []string{""}
	}
	id := NewTempID()
	doc, err := app.OpenOrCreateByExDocID(req.Blank, req.PeriodType, period, id)
	if err != nil {
		logf(l, "fields: OpenOrCreateByExDocID: %v", err)
		trash(app, id, l)
		return nil, FromErr(err)
	}
	out := map[string][]string{}
	var firstErr error
	for _, name := range sets {
		names, err := datasetFields(doc, name)
		if err != nil {
			firstErr = err
			break
		}
		out[name] = names
	}
	if err := doc.Close(); err != nil {
		logf(l, "fields: Close: %v", err)
	}
	doc.Release()
	trash(app, id, l)
	if firstErr != nil {
		logf(l, "fields: %v", firstErr)
		return nil, FromErr(firstErr)
	}
	return out, nil
}

func datasetFields(doc Doc, name string) ([]string, error) {
	rs, err := doc.DataSet(name)
	if err != nil {
		return nil, err
	}
	defer rs.Release()
	return rs.FieldNames()
}
