package medoc

import (
	"encoding/json"
	"fmt"
	"math"
	"strings"
)

// IncomingRequest is the body of POST /v1/incoming (v1.2).
type IncomingRequest struct {
	DateFrom string `json:"date_from"`
	DateTo   string `json:"date_to"`
	DocType  *int   `json:"doc_type"` // omitted → -1 (all)
	Move     *int   `json:"move"`     // omitted → -1 (all); 0 incoming, 1 outgoing
	// Extension: when edrpou is given the company open in M.E.Doc must match.
	Edrpou string `json:"edrpou"`
	Dept   string `json:"dept"`
}

// IncomingResult is the answer of POST /v1/incoming (without "ok").
type IncomingResult struct {
	Rows      []Record `json:"rows"`
	Truncated bool     `json:"truncated"`
}

// Read limits.
const (
	IncomingMaxRows = 5000
	// ReadMaxRows guards a table walk against a cursor that never reaches EOF.
	ReadMaxRows = 100000
)

func intOr(p *int, def int) int {
	if p == nil {
		return def
	}
	return *p
}

// Incoming implements /v1/incoming: GetPrimaryDocs().GetPrimaryReestr(doc_type,
// move, from, to), walked First / EOF / Next, every field of every row, at most
// IncomingMaxRows rows (truncated: true when more remain).
func Incoming(app App, req *IncomingRequest, l Logger) (*IncomingResult, *Error) {
	from, err := ParseDate(req.DateFrom)
	if err != nil {
		return nil, Errf(CodeBadRequest, "date_from — %v", err)
	}
	to, err := ParseDate(req.DateTo)
	if err != nil {
		return nil, Errf(CodeBadRequest, "date_to — %v", err)
	}
	if to.Before(from) {
		return nil, Errf(CodeBadRequest, "date_to раніше за date_from")
	}
	docType, move := intOr(req.DocType, -1), intOr(req.Move, -1)
	if _, e := CheckFirm(app, req.Edrpou, req.Dept, l); e != nil {
		return nil, e
	}
	pd, err := app.GetPrimaryDocs()
	if err != nil {
		logf(l, "incoming: GetPrimaryDocs: %v", err)
		return nil, FromErr(err)
	}
	defer pd.Release()
	rs, err := pd.GetPrimaryReestr(docType, move, from, to)
	if err != nil {
		logf(l, "incoming: GetPrimaryReestr(%d, %d, %s, %s): %v", docType, move, req.DateFrom, req.DateTo, err)
		return nil, FromErr(err)
	}
	defer rs.Release()
	rows, more, err := walk(rs, IncomingMaxRows)
	if err != nil {
		logf(l, "incoming: register: %v", err)
		return nil, FromErr(err)
	}
	logf(l, "incoming: %s..%s type=%d move=%d: %d rows, truncated=%v", req.DateFrom, req.DateTo, docType, move, len(rows), more)
	return &IncomingResult{Rows: rows, Truncated: more}, nil
}

// walk reads every record: First; while !EOF { Values; Next }. more is true
// when max records were read and the cursor is not at EOF yet.
func walk(rs Recordset, max int) (rows []Record, more bool, err error) {
	rows = []Record{}
	if err := rs.First(); err != nil {
		return rows, false, err
	}
	for {
		eof, err := rs.EOF()
		if err != nil {
			return rows, false, err
		}
		if eof {
			return rows, false, nil
		}
		if len(rows) >= max {
			return rows, true, nil
		}
		rec, err := rs.Values()
		if err != nil {
			return rows, false, err
		}
		rows = append(rows, rec)
		if err := rs.Next(); err != nil {
			return rows, false, err
		}
	}
}

// ReadRequest is the body of POST /v1/read (v1.2): card_code or id.
type ReadRequest struct {
	CardCode json.Number `json:"card_code"` // number or numeric string
	ID       string      `json:"id"`
	// Extension: when edrpou is given the company open in M.E.Doc must match.
	Edrpou string `json:"edrpou"`
	Dept   string `json:"dept"`

	code int
}

// Validate parses card_code.
func (r *ReadRequest) Validate() *Error {
	r.ID = strings.TrimSpace(r.ID)
	if r.CardCode != "" {
		n, err := r.CardCode.Int64()
		if err != nil || n < 0 || n > math.MaxInt32 {
			return Errf(CodeBadRequest, "card_code має бути цілим числом від 1 до %d", math.MaxInt32)
		}
		r.code = int(n)
	}
	if r.code == 0 && r.ID == "" {
		return Errf(CodeBadRequest, "Потрібен card_code або id")
	}
	return nil
}

// ReadResult is the answer of POST /v1/read (without "ok").
type ReadResult struct {
	CharCode *string             `json:"char_code"`
	Main     Record              `json:"main"`
	Tables   map[string][]Record `json:"tables"`
	XML      *string             `json:"xml"`
	// Warnings is an extension: tables that could not be read completely.
	Warnings []string `json:"warnings,omitempty"`
}

// Read implements /v1/read: open by card code (or ExDocID), read the body
// (one record) and tables TAB1..TAB40 (missing ones skipped, stop after 3 in
// a row, every record First / EOF / Next), Close, then the XML via
// GetDocSigning().GetDocSign(card_code, id|"", 1) — a failure there gives
// xml: null. char_code is Doc.CharCode, null when the object has none.
func Read(app App, req *ReadRequest, l Logger) (*ReadResult, *Error) {
	if e := req.Validate(); e != nil {
		return nil, e
	}
	if _, e := CheckFirm(app, req.Edrpou, req.Dept, l); e != nil {
		return nil, e
	}
	var (
		doc Doc
		err error
	)
	what := "id " + req.ID
	if req.code != 0 {
		what = fmt.Sprintf("card_code %d", req.code)
		doc, err = app.OpenDocumentByCode(req.code)
	} else {
		doc, err = app.OpenDocumentByExDocID(req.ID)
	}
	if err != nil {
		logf(l, "read: open %s: %v", what, err)
		return nil, FromErr(err)
	}
	res := &ReadResult{Main: Record{}, Tables: map[string][]Record{}}
	closed := false
	defer func() {
		if !closed {
			if err := doc.Close(); err != nil {
				logf(l, "read: Close: %v", err)
			}
		}
		doc.Release()
	}()

	if cc, err := doc.CharCode(); err == nil {
		res.CharCode = &cc
	} else {
		logf(l, "read: Doc.CharCode: %v", err)
	}

	main, err := readBody(doc)
	if err != nil {
		logf(l, "read: %s: body: %v", what, err)
		return nil, FromErr(err)
	}
	res.Main = main

	misses := 0
	for t := 1; t <= calMaxTables && misses < calMaxMisses; t++ {
		name := fmt.Sprintf("TAB%d", t)
		rows, found, err := readTable(doc, name)
		if !found {
			if err != nil {
				logf(l, "read: DataSets(%s): %v", name, err)
			}
			misses++
			continue
		}
		misses = 0
		if err != nil {
			logf(l, "read: %s: %v", name, err)
			res.Warnings = append(res.Warnings, name+": "+err.Error())
		}
		res.Tables[name] = rows
	}

	closed = true
	if err := doc.Close(); err != nil {
		logf(l, "read: Close: %v", err)
		return nil, FromErr(err)
	}

	res.XML = readXML(app, req.code, req.ID, l)
	logf(l, "read: %s: %d body fields, %d tables, xml=%v", what, len(res.Main), len(res.Tables), res.XML != nil)
	return res, nil
}

// readBody reads the single record of Doc.DataSets().
func readBody(doc Doc) (Record, error) {
	rs, err := doc.DataSet("")
	if err != nil {
		return nil, err
	}
	defer rs.Release()
	if err := rs.First(); err != nil {
		return nil, err
	}
	rec, err := rs.Values()
	if err != nil {
		return nil, err
	}
	if rec == nil {
		rec = Record{}
	}
	return rec, nil
}

// readTable reads all records of DataSets(name). found == false: the data
// set does not exist (exception on DataSets / Fields or no fields).
func readTable(doc Doc, name string) (rows []Record, found bool, err error) {
	rs, err := doc.DataSet(name)
	if err != nil {
		return nil, false, err
	}
	defer rs.Release()
	names, err := rs.FieldNames()
	if err != nil {
		return nil, false, err
	}
	if len(names) == 0 {
		return nil, false, nil
	}
	rows, more, err := walk(rs, ReadMaxRows)
	if err == nil && more {
		err = fmt.Errorf("прочитано лише перші %d рядків", ReadMaxRows)
	}
	return rows, true, err
}

// readXML returns GetDocSigning().GetDocSign(code, id, 1), nil on any failure
// or an empty answer.
func readXML(app App, code int, id string, l Logger) *string {
	sg, err := app.GetDocSigning()
	if err != nil {
		logf(l, "read: GetDocSigning: %v", err)
		return nil
	}
	defer sg.Release()
	xml, err := sg.GetDocSign(code, id, 1)
	if err != nil {
		logf(l, "read: GetDocSign(%d, %q, 1): %v", code, id, err)
		return nil
	}
	if strings.TrimSpace(xml) == "" {
		return nil
	}
	return &xml
}
