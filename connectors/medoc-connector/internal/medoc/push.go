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

// PushDoc is one document of POST /v1/push.
type PushDoc struct {
	ID     string `json:"id"`
	Blank  string `json:"blank"`
	Period string `json:"period"`
	Steps  []Step `json:"steps"`

	period time.Time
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
		t, err := ParseDate(d.Period)
		if err != nil {
			return Errf(CodeBadRequest, "Документ %s: period — %v", d.ID, err)
		}
		d.period = t
	}
	return nil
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
func CheckFirm(app App, edrpou, dept string, l Logger) *Error {
	if strings.TrimSpace(edrpou) == "" {
		return nil
	}
	cur, err := app.GetCurrEdrpou()
	if err != nil {
		logf(l, "COM GetCurrEdrpou: %v", err)
		return FromErr(err)
	}
	curDept, err := app.GetCurrDept()
	if err != nil {
		logf(l, "COM GetCurrDept: %v", err)
		return FromErr(err)
	}
	if normEdrpou(cur) != normEdrpou(edrpou) || normDept(curDept) != normDept(dept) {
		return Errf(CodeFirmMismatch,
			"Підприємство відкрите в M.E.Doc (ЄДРПОУ %s, філія %s) не відповідає вибраному в HiveFirm (ЄДРПОУ %s, філія %s)",
			strings.TrimSpace(cur), showDept(curDept), strings.TrimSpace(edrpou), showDept(dept))
	}
	org, err := app.SeekOrg(edrpou, dept)
	if err != nil {
		logf(l, "COM SeekOrg: %v", err)
		return FromErr(err)
	}
	logf(l, "SeekOrg(%s, %q) = %d", edrpou, dept, org)
	return nil
}

// errLicence marks a DisableScripts failure inside pushDoc.
type errLicence struct{ err error }

func (e errLicence) Error() string { return e.err.Error() }

// Push runs the «Медова стиковка» sequence for every document (request must be validated).
// A non-nil *Error means the whole transfer failed (firm_mismatch, licence,
// …); the partial result is still returned.
func Push(app App, req *PushRequest, l Logger) (*PushResult, *Error) {
	res := &PushResult{Results: []DocResult{}}
	if e := CheckFirm(app, req.Edrpou, req.Dept, l); e != nil {
		return res, e
	}
	var pushed []int // indexes into res.Results
	for i := range req.Docs {
		d := &req.Docs[i]
		warnings, err := pushDoc(app, d, l)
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
func pushDoc(app App, d *PushDoc, l Logger) (warnings []string, err error) {
	doc, err := app.OpenOrCreateByExDocID(d.Blank, d.period, d.ID)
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
	Blank    string   `json:"blank"`
	Period   string   `json:"period"`
	Datasets []string `json:"datasets"`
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
	sets := req.Datasets
	if len(sets) == 0 {
		sets = []string{""}
	}
	id := NewTempID()
	doc, err := app.OpenOrCreateByExDocID(req.Blank, period, id)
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
