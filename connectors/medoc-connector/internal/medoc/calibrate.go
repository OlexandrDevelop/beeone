package medoc

import (
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"strconv"
	"strings"
	"time"
)

// CalibrateRequest is the body of POST /v1/calibrate.
type CalibrateRequest struct {
	Blank      string `json:"blank"`
	Period     string `json:"period"`
	PeriodType int    `json:"period_type"`
	Kind       string `json:"kind"`
	// Extension: company for primary documents (SeekOrg). Empty — the company
	// open in M.E.Doc.
	Edrpou string `json:"edrpou"`
	Dept   string `json:"dept"`
}

// CalField is one element of "fields": the marker written into a field.
type CalField struct {
	Dataset string `json:"dataset"`
	Name    string `json:"name"`
	Marker  string `json:"marker"`
	Kind    string `json:"kind"` // number | string | date
	Row     int    `json:"row"`
	Type    string `json:"type,omitempty"` // DataType/Type of the field object, if any
}

// CalibrateResult is the answer of POST /v1/calibrate (without "ok").
type CalibrateResult struct {
	Blank    string     `json:"blank"`
	Fields   []CalField `json:"fields"`
	Skipped  []string   `json:"skipped"`
	XML      string     `json:"xml"`
	Warnings []string   `json:"warnings"`
}

// Calibration limits and markers.
const (
	CalIDPrefix     = "HFCAL-"
	calMaxTables    = 40
	calMaxMisses    = 3
	calNumberBase   = 900000
	calRow2Offset   = 50000
	calStringPrefix = "Z"
	calRow2Prefix   = "Y"
)

// calDateBase + n days is the date marker.
var calDateBase = time.Date(2001, 1, 1, 0, 0, 0, 0, time.UTC)

// NewCalID makes the temporary ExDocID of /v1/calibrate; replaceable in tests.
var NewCalID = func(blank string) string {
	b := make([]byte, 6)
	_, _ = rand.Read(b)
	return CalIDPrefix + blank + "-" + hex.EncodeToString(b)
}

// calMarkers returns the candidate values for field n in row (1|2), in the
// order they are tried: number, string, date.
func calMarkers(n, row int) []struct {
	kind   string
	value  Value
	marker string
} {
	num, str, days := calNumberBase+n, calStringPrefix+strconv.Itoa(n), n
	if row == 2 {
		num, str, days = num+calRow2Offset, calRow2Prefix+strconv.Itoa(n), n+calRow2Offset
	}
	d := calDateBase.AddDate(0, 0, days)
	return []struct {
		kind   string
		value  Value
		marker string
	}{
		{"number", Value{Kind: KindInt, I: int32(num)}, strconv.Itoa(num)},
		{"string", Value{Kind: KindString, S: str}, str},
		{"date", Value{Kind: KindDate, T: d}, d.Format("2006-01-02")},
	}
}

// calibrator fills one document with markers.
type calibrator struct {
	n       int // fields numbered so far (document-wide)
	res     *CalibrateResult
	skipped map[string]bool
}

func (c *calibrator) skip(dataset, name string) {
	key := name
	if dataset != "" {
		key = dataset + "." + name
	}
	if !c.skipped[key] {
		c.skipped[key] = true
		c.res.Skipped = append(c.res.Skipped, key)
	}
}

// fillRow writes markers into every field; nums are the field numbers.
func (c *calibrator) fillRow(rs Recordset, dataset string, infos []FieldInfo, nums []int, row int, l Logger) {
	for i, f := range infos {
		ok := false
		for _, m := range calMarkers(nums[i], row) {
			err := rs.SetField(f.Name, m.value)
			if err == nil {
				c.res.Fields = append(c.res.Fields, CalField{Dataset: dataset, Name: f.Name, Marker: m.marker, Kind: m.kind, Row: row, Type: f.Type})
				ok = true
				break
			}
			logf(l, "calibrate: %s.%s = %s: %v", dataset, f.Name, m.value, err)
			var nf *FieldNotFoundError
			if errors.As(err, &nf) {
				break
			}
		}
		if !ok {
			c.skip(dataset, f.Name)
		}
	}
}

// dataset fills one data set. found == false: the data set does not exist
// (exception on DataSets or no fields). err only for the body (DataSets()
// or its Fields failed): without it there is nothing to calibrate.
func (c *calibrator) dataset(doc Doc, name string, l Logger) (found bool, err error) {
	rs, err := doc.DataSet(name)
	if err != nil {
		if name == "" {
			return false, err
		}
		logf(l, "calibrate: DataSets(%s): %v", name, err)
		return false, nil
	}
	defer rs.Release()
	infos, err := rs.FieldInfos()
	if err != nil {
		if name == "" {
			return false, err
		}
		logf(l, "calibrate: DataSets(%s).Fields: %v", name, err)
		return false, nil
	}
	if len(infos) == 0 {
		return false, nil
	}
	nums := make([]int, len(infos))
	for i := range infos {
		c.n++
		nums[i] = c.n
	}
	// A failing Edit/Append/Post (e.g. validation of a required field) is a
	// warning: the markers of this data set may be missing from the XML.
	warn := func(err error) (bool, error) {
		label := name
		if label == "" {
			label = "MAIN"
		}
		logf(l, "calibrate: %s: %v", label, err)
		c.res.Warnings = append(c.res.Warnings, label+": "+err.Error())
		return true, nil
	}
	if name == "" {
		// Header as in push: Edit; Append; Post; fields; Post.
		for _, call := range []func() error{rs.Edit, rs.Append, rs.Post} {
			if err := call(); err != nil {
				return warn(err)
			}
		}
		c.fillRow(rs, name, infos, nums, 1, l)
		if err := rs.Post(); err != nil {
			return warn(err)
		}
		return true, nil
	}
	// Table, 2 rows: Edit; fields; Post; Append; Edit; fields; Post.
	if err := rs.Edit(); err != nil {
		return warn(err)
	}
	c.fillRow(rs, name, infos, nums, 1, l)
	for _, call := range []func() error{rs.Post, rs.Append, rs.Edit} {
		if err := call(); err != nil {
			return warn(err)
		}
	}
	c.fillRow(rs, name, infos, nums, 2, l)
	if err := rs.Post(); err != nil {
		return warn(err)
	}
	return true, nil
}

// Calibrate implements /v1/calibrate: a temporary document is filled with a
// marker in every field of the body and of tables TAB1..TAB40, saved, its
// DPS XML taken via GetDocSigning().GetDocSign(0, id, 1), and moved to trash
// (always, also after an error).
func Calibrate(app App, req *CalibrateRequest, l Logger) (*CalibrateResult, *Error) {
	if strings.TrimSpace(req.Blank) == "" {
		return nil, Errf(CodeBadRequest, "Немає blank")
	}
	period, date, e := validateTarget("", &req.Kind, req.Period, req.PeriodType, "", "")
	if e != nil {
		return nil, e
	}
	s := &session{}
	defer s.release()
	if req.Kind == KindPrimary {
		org, e := resolveOrg(app, req.Edrpou, req.Dept, l)
		if e != nil {
			return nil, e
		}
		s.org = org
	} else if _, e := CheckFirm(app, req.Edrpou, req.Dept, l); e != nil {
		return nil, e
	}

	id := NewCalID(req.Blank)
	logf(l, "calibrate: %s kind=%s period=%s type=%d id=%s", req.Blank, req.Kind, req.Period, req.PeriodType, id)
	defer trash(app, id, l)

	res := &CalibrateResult{Blank: req.Blank, Fields: []CalField{}, Skipped: []string{}, Warnings: []string{}}
	doc, err := openDoc(app, s, req.Blank, id, docTarget{kind: req.Kind, periodType: req.PeriodType, period: period, date: date})
	if err != nil {
		logf(l, "calibrate: open: %v", err)
		return nil, FromErr(err)
	}
	closed := false
	defer func() {
		if !closed {
			if err := doc.Close(); err != nil {
				logf(l, "calibrate: Close: %v", err)
			}
		}
		doc.Release()
	}()

	if err := doc.DisableScripts(); err != nil {
		logf(l, "calibrate: licence: %v", err)
		return nil, &Error{Code: CodeLicence, Message: err.Error()}
	}
	c := &calibrator{res: res, skipped: map[string]bool{}}
	if _, err := c.dataset(doc, "", l); err != nil {
		logf(l, "calibrate: body: %v", err)
		return nil, FromErr(err)
	}
	misses := 0
	for t := 1; t <= calMaxTables && misses < calMaxMisses; t++ {
		name := fmt.Sprintf("TAB%d", t)
		if found, _ := c.dataset(doc, name, l); found {
			misses = 0
		} else {
			misses++
		}
	}
	for _, step := range []struct {
		name string
		fn   func() error
	}{{"EnableScripts", doc.EnableScripts}, {"Save", func() error { return doc.Save(1) }}, {"Close", doc.Close}} {
		if err := step.fn(); err != nil {
			logf(l, "calibrate: %s: %v", step.name, err)
			if step.name == "Close" {
				closed = true
			}
			return nil, FromErr(err)
		}
	}
	closed = true

	sg, err := app.GetDocSigning()
	if err != nil {
		logf(l, "calibrate: GetDocSigning: %v", err)
		return nil, FromErr(err)
	}
	defer sg.Release()
	xml, err := sg.GetDocSign(0, id, 1)
	if err != nil {
		logf(l, "calibrate: GetDocSign: %v", err)
		return nil, FromErr(err)
	}
	if strings.TrimSpace(xml) == "" {
		res.Warnings = append(res.Warnings, "GetDocSign повернув порожній XML")
	}
	res.XML = xml
	logf(l, "calibrate: %s: %d markers, %d skipped, xml %d chars", req.Blank, len(res.Fields), len(res.Skipped), len(xml))
	return res, nil
}

// TemplateKind is the first argument of GetPrimaryDocs().GetTemplate.
const TemplateKind = 7

// Template implements /v1/template: App.GetPrimaryDocs().GetTemplate(7, blank).
func Template(app App, blank string, l Logger) (string, *Error) {
	if strings.TrimSpace(blank) == "" {
		return "", Errf(CodeBadRequest, "Немає blank")
	}
	pd, err := app.GetPrimaryDocs()
	if err != nil {
		logf(l, "template: GetPrimaryDocs: %v", err)
		return "", FromErr(err)
	}
	defer pd.Release()
	xml, err := pd.GetTemplate(TemplateKind, blank)
	if err != nil {
		logf(l, "template: GetTemplate(%d, %s): %v", TemplateKind, blank, err)
		return "", FromErr(err)
	}
	return xml, nil
}
