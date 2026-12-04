package medoc_test

import (
	"encoding/base64"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"beeone_app/medoc-connector/internal/medoc"
	"beeone_app/medoc-connector/internal/medoctest"
)

func rec(kv ...any) medoc.Record {
	out := medoc.Record{}
	for i := 0; i < len(kv); i += 2 {
		out = append(out, medoc.RecField{Name: kv[i].(string), Value: kv[i+1]})
	}
	return out
}

func incoming(t *testing.T, f *medoctest.Fake, js string) (*medoc.IncomingResult, *medoc.Error) {
	t.Helper()
	var req medoc.IncomingRequest
	if err := json.Unmarshal([]byte(js), &req); err != nil {
		t.Fatal(err)
	}
	app, err := f.Factory()
	if err != nil {
		t.Fatal(err)
	}
	res, e := medoc.Incoming(app, &req, nil)
	app.Release()
	if n := f.Live(); n != 0 {
		t.Errorf("%d COM objects not released", n)
	}
	return res, e
}

func TestIncomingSequence(t *testing.T) {
	f := medoctest.New()
	f.Rows = map[string][]medoc.Record{medoctest.ReestrName: {
		rec("CardCode", int64(101), "Doc_move", int64(0), "Doc_Date", "2026-11-03", "Vatsum", 200.5, "CharCode", "J1201016"),
		rec("CardCode", int64(102), "Doc_move", int64(1), "Doc_Date", "2026-11-04T10:15:00", "Vatsum", nil, "CharCode", "1С82ВН"),
	}}
	res, e := incoming(t, f, `{"date_from":"2026-11-01","date_to":"2026-11-30"}`)
	if e != nil {
		t.Fatal(e)
	}
	eqCalls(t, f.Log(), []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.GetPrimaryDocs()",
		"PD.GetPrimaryReestr(-1,-1,2026-11-01,2026-11-30)", // omitted doc_type/move → -1
		"RS[REESTR].First()",
		"RS[REESTR].EOF", "RS[REESTR].Values", "RS[REESTR].Next()",
		"RS[REESTR].EOF", "RS[REESTR].Values", "RS[REESTR].Next()",
		"RS[REESTR].EOF",
	})
	if res.Truncated || len(res.Rows) != 2 {
		t.Fatalf("%+v", res)
	}
	b, _ := json.Marshal(struct {
		OK bool `json:"ok"`
		*medoc.IncomingResult
	}{true, res})
	want := `{"ok":true,"rows":[{"CardCode":101,"Doc_move":0,"Doc_Date":"2026-11-03","Vatsum":200.5,"CharCode":"J1201016"},` +
		`{"CardCode":102,"Doc_move":1,"Doc_Date":"2026-11-04T10:15:00","Vatsum":null,"CharCode":"1С82ВН"}],"truncated":false}`
	if string(b) != want {
		t.Errorf("json\n got %s\nwant %s", b, want)
	}
}

func TestIncomingExplicitArgsAndEmpty(t *testing.T) {
	f := medoctest.New()
	res, e := incoming(t, f, `{"date_from":"2026-11-01","date_to":"2026-11-01","doc_type":3,"move":0,"edrpou":"12345678"}`)
	if e != nil {
		t.Fatal(e)
	}
	eqCalls(t, f.Log(), []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.GetCurrEdrpou()", "App.GetCurrDept()", "App.SeekOrg(12345678,)",
		"App.GetPrimaryDocs()",
		"PD.GetPrimaryReestr(3,0,2026-11-01,2026-11-01)",
		"RS[REESTR].First()", "RS[REESTR].EOF",
	})
	b, _ := json.Marshal(res)
	if string(b) != `{"rows":[],"truncated":false}` {
		t.Errorf("%s", b)
	}
}

func TestIncomingTruncated(t *testing.T) {
	f := medoctest.New()
	rows := make([]medoc.Record, medoc.IncomingMaxRows+1)
	for i := range rows {
		rows[i] = rec("CardCode", int64(i))
	}
	f.Rows = map[string][]medoc.Record{medoctest.ReestrName: rows}
	res, e := incoming(t, f, `{"date_from":"2026-01-01","date_to":"2026-12-31","doc_type":-1,"move":-1}`)
	if e != nil {
		t.Fatal(e)
	}
	if !res.Truncated || len(res.Rows) != medoc.IncomingMaxRows {
		t.Fatalf("truncated=%v rows=%d", res.Truncated, len(res.Rows))
	}
	log := f.Log()
	if got := strings.Count(strings.Join(log, "|"), "RS[REESTR].Values"); got != medoc.IncomingMaxRows {
		t.Errorf("Values x%d", got)
	}
	if log[len(log)-1] != "RS[REESTR].EOF" {
		t.Errorf("last call %s", log[len(log)-1])
	}

	// Exactly 5000 rows: not truncated.
	f = medoctest.New()
	f.Rows = map[string][]medoc.Record{medoctest.ReestrName: rows[:medoc.IncomingMaxRows]}
	res, _ = incoming(t, f, `{"date_from":"2026-01-01","date_to":"2026-12-31"}`)
	if res.Truncated || len(res.Rows) != medoc.IncomingMaxRows {
		t.Errorf("5000: truncated=%v rows=%d", res.Truncated, len(res.Rows))
	}
}

func TestIncomingErrors(t *testing.T) {
	for _, js := range []string{
		`{"date_to":"2026-11-30"}`,
		`{"date_from":"2026-11-01","date_to":"30.11.2026"}`,
		`{"date_from":"2026-11-30","date_to":"2026-11-01"}`,
	} {
		f := medoctest.New()
		if _, e := incoming(t, f, js); e == nil || e.Code != medoc.CodeBadRequest {
			t.Errorf("%s: %v", js, e)
		}
		if len(f.Log()) != 1 {
			t.Errorf("%s: COM touched: %v", js, f.Log())
		}
	}
	f := medoctest.New()
	f.Rows = map[string][]medoc.Record{medoctest.ReestrName: {rec("A", int64(1)), rec("A", int64(2))}}
	f.FailOn["RS[REESTR].Next()"] = errors.New("Помилка бази")
	if _, e := incoming(t, f, `{"date_from":"2026-11-01","date_to":"2026-11-30"}`); e == nil || e.Code != medoc.CodeMedocError || e.Message != "Помилка бази" {
		t.Errorf("Next failure: %v", e)
	}
	f = medoctest.New()
	f.FailOn["PD.GetPrimaryReestr(-1,-1,2026-11-01,2026-11-30)"] = errors.New("Немає доступу")
	if _, e := incoming(t, f, `{"date_from":"2026-11-01","date_to":"2026-11-30"}`); e == nil || e.Code != medoc.CodeMedocError {
		t.Errorf("reestr failure: %v", e)
	}
}

func read(t *testing.T, f *medoctest.Fake, js string) (*medoc.ReadResult, *medoc.Error) {
	t.Helper()
	var req medoc.ReadRequest
	if err := json.Unmarshal([]byte(js), &req); err != nil {
		t.Fatal(err)
	}
	app, err := f.Factory()
	if err != nil {
		t.Fatal(err)
	}
	res, e := medoc.Read(app, &req, nil)
	app.Release()
	if n := f.Live(); n != 0 {
		t.Errorf("%d COM objects not released", n)
	}
	return res, e
}

func TestReadBodyAndTablesWithGaps(t *testing.T) {
	f := medoctest.New()
	f.CharCode = "J1201016"
	f.Fields = map[string][]string{"": {"N2_11", "HFILL"}, "TAB1": {"TAB1_A1", "TAB1_A13"}, "TAB3": {}, "TAB4": {"TAB4_X"}, "TAB9": {"never"}}
	f.Rows = map[string][]medoc.Record{
		"":     {rec("N2_11", "15", "HFILL", "2026-11-15")},
		"TAB1": {rec("TAB1_A1", int64(1), "TAB1_A13", "Товар"), rec("TAB1_A1", int64(2), "TAB1_A13", "Послуга")},
	}
	f.FailOn["Doc.DataSets(TAB2)"] = errors.New("Набір даних TAB2 не знайдено")
	res, e := read(t, f, `{"card_code":123456}`)
	if e != nil {
		t.Fatal(e)
	}
	eqCalls(t, f.Log(), []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.OpenDocumentByCode(123456)",
		"Doc.CharCode",
		"Doc.DataSets()", "RS[].First()", "RS[].Values",
		"Doc.DataSets(TAB1)", "RS[TAB1].Fields",
		"RS[TAB1].First()",
		"RS[TAB1].EOF", "RS[TAB1].Values", "RS[TAB1].Next()",
		"RS[TAB1].EOF", "RS[TAB1].Values", "RS[TAB1].Next()",
		"RS[TAB1].EOF",
		"Doc.DataSets(TAB2)",                    // exception: missing
		"Doc.DataSets(TAB3)", "RS[TAB3].Fields", // no fields: missing
		"Doc.DataSets(TAB4)", "RS[TAB4].Fields", // exists, no rows
		"RS[TAB4].First()", "RS[TAB4].EOF",
		"Doc.DataSets(TAB5)", "RS[TAB5].Fields",
		"Doc.DataSets(TAB6)", "RS[TAB6].Fields",
		"Doc.DataSets(TAB7)", "RS[TAB7].Fields", // 3 misses in a row → stop (TAB9 never asked)
		"Doc.Close()",
		"App.GetDocSigning()",
		"Signing.GetDocSign(123456,,1)",
	})
	if res.CharCode == nil || *res.CharCode != "J1201016" || res.XML == nil || *res.XML != f.SignXML {
		t.Errorf("%+v", res)
	}
	b, _ := json.Marshal(struct {
		OK bool `json:"ok"`
		*medoc.ReadResult
	}{true, res})
	want := `{"ok":true,"char_code":"J1201016","main":{"N2_11":"15","HFILL":"2026-11-15"},` +
		`"tables":{"TAB1":[{"TAB1_A1":1,"TAB1_A13":"Товар"},{"TAB1_A1":2,"TAB1_A13":"Послуга"}],"TAB4":[]},"xml":"PERFQ0xBUj4="}`
	if string(b) != want {
		t.Errorf("json\n got %s\nwant %s", b, want)
	}
}

func TestReadByIDToleratesXMLAndCharCodeFailures(t *testing.T) {
	f := medoctest.New()
	f.Fields = map[string][]string{"": {"N"}}
	f.Rows = map[string][]medoc.Record{"": {rec("N", nil)}}
	f.FailOn["Doc.CharCode"] = errors.New("Unknown name")
	f.FailOn["Signing.GetDocSign(0,6f1c-1,1)"] = errors.New("Документ не підписано")
	res, e := read(t, f, `{"id":"6f1c-1"}`)
	if e != nil {
		t.Fatal(e)
	}
	log := f.Log()
	if log[1] != "App.OpenDocumentByExDocID(6f1c-1)" || log[len(log)-1] != "Signing.GetDocSign(0,6f1c-1,1)" {
		t.Errorf("calls %v", log)
	}
	b, _ := json.Marshal(res)
	if string(b) != `{"char_code":null,"main":{"N":null},"tables":{},"xml":null}` {
		t.Errorf("%s", b)
	}

	f = medoctest.New()
	f.FailOn["App.GetDocSigning()"] = errors.New("немає")
	f.SignXML = ""
	if res, e := read(t, f, `{"id":"X"}`); e != nil || res.XML != nil {
		t.Errorf("GetDocSigning failure: %v %+v", e, res)
	}
	f = medoctest.New()
	f.SignXML = "  "
	if res, e := read(t, f, `{"id":"X"}`); e != nil || res.XML != nil {
		t.Errorf("empty xml: %v %+v", e, res)
	}
}

func TestReadFailures(t *testing.T) {
	f := medoctest.New()
	f.FailOn["App.OpenDocumentByCode(5)"] = errors.New("Документ не знайдено")
	if _, e := read(t, f, `{"card_code":"5"}`); e == nil || e.Code != medoc.CodeMedocError || e.Message != "Документ не знайдено" {
		t.Errorf("open: %v", e)
	}
	if strings.Contains(strings.Join(f.Log(), "|"), "Close") {
		t.Errorf("Close without a document: %v", f.Log())
	}

	// Body failure: document still closed and released.
	f = medoctest.New()
	f.FailOn["RS[].Values"] = errors.New("Помилка")
	if _, e := read(t, f, `{"id":"X"}`); e == nil || e.Code != medoc.CodeMedocError {
		t.Errorf("body: %v", e)
	}
	if n := strings.Count(strings.Join(f.Log(), "|"), "Doc.Close()"); n != 1 {
		t.Errorf("Close x%d: %v", n, f.Log())
	}

	// A table that breaks mid-walk keeps its rows and gives a warning.
	f = medoctest.New()
	f.Fields = map[string][]string{"TAB1": {"A"}}
	f.Rows = map[string][]medoc.Record{"TAB1": {rec("A", int64(1)), rec("A", int64(2))}}
	f.FailOnce["RS[TAB1].Next()"] = errors.New("Курсор")
	res, e := read(t, f, `{"id":"X"}`)
	if e != nil {
		t.Fatal(e)
	}
	if len(res.Tables["TAB1"]) != 1 || len(res.Warnings) != 1 || res.Warnings[0] != "TAB1: Курсор" {
		t.Errorf("%+v", res)
	}

	for _, js := range []string{`{}`, `{"card_code":0}`, `{"card_code":-1}`, `{"card_code":1.5}`, `{"card_code":9999999999}`, `{"id":"  "}`} {
		var req medoc.ReadRequest
		if err := json.Unmarshal([]byte(js), &req); err != nil {
			t.Fatalf("%s: %v", js, err)
		}
		if e := req.Validate(); e == nil || e.Code != medoc.CodeBadRequest {
			t.Errorf("%s: %v", js, e)
		}
	}
}

func b64(s string) string { return base64.StdEncoding.EncodeToString([]byte(s)) }

func TestAttachmentsAfterClose(t *testing.T) {
	tmp := t.TempDir()
	medoc.AttachDir = func(id string) string { return filepath.Join(tmp, id) }
	long := strings.Repeat("Видаткова накладна ", 4) + "269.pdf" // 83 characters
	f := medoctest.New()
	f.AppendixCodes = map[string]int{"Акт (2).pdf": 4}
	f.FailOn["PD.AddAppendix(scan.png,P1,0)"] = errors.New("Файл зайнятий")
	res, e := run(t, f, `{"edrpou":"12345678","docs":[
		{"id":"P1","kind":"primary","blank":"1С82ВН","steps":[],"attachments":[
			{"name":"Акт.pdf","content":"`+b64("PDF-1")+`"},
			{"name":"`+long+`","content":"`+b64("PDF-2")+`"},
			{"name":"Акт.pdf","content":"`+b64("PDF-3")+`"},
			{"name":"scan.png","content":"`+b64("PNG")+`"}]}],"send":1}`)
	if e != nil {
		t.Fatal(e)
	}
	short := "Видаткова накладна Видаткова накладна Видатков.pdf"
	if n := len([]rune(short)); n != 50 {
		t.Fatalf("short name has %d characters", n)
	}
	eqCalls(t, f.Log(), []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.GetCurrEdrpou()", "App.GetCurrDept()", "App.SeekOrg(12345678,)",
		"App.GetPrimaryDocs()",
		"PD.OpenOrCreateDocument(7,1С82ВН,<missing>,<missing>,P1,0)",
		"Doc.DisableScripts()", "Doc.EnableScripts()", "Doc.Save(1)", "Doc.Close()",
		// after Close, in the given order, same PrimaryDocs
		"PD.AddAppendix(Акт.pdf,P1,0)",
		"PD.AddAppendix(" + short + ",P1,0)",
		"PD.AddAppendix(Акт (2).pdf,P1,0)",
		"PD.AddAppendix(scan.png,P1,0)",
		// before sending
		"App.GetDocSender()", "Sender.Add(P1)", "Sender.Send(1)",
		"App.GetSendSTTByExDocID(P1)", "App.GetDocStatus(P1)",
	})
	r := res.Results[0]
	wantW := []string{"Вкладення Акт.pdf: задовге ім'я (код 4)", "Вкладення scan.png: Файл зайнятий"}
	if !r.OK || !reflect.DeepEqual(r.Warnings, wantW) {
		t.Errorf("%+v", r)
	}
	wantData := []string{"PDF-1", "PDF-2", "PDF-3", "PNG"}
	if len(f.Appended) != 4 {
		t.Fatalf("%+v", f.Appended)
	}
	for i, a := range f.Appended {
		if a.Err != nil || string(a.Data) != wantData[i] || filepath.Dir(a.Path) != filepath.Join(tmp, "P1") {
			t.Errorf("appendix %d: %+v", i, a)
		}
	}
	if _, err := os.Stat(filepath.Join(tmp, "P1")); !os.IsNotExist(err) {
		t.Errorf("temp folder not removed: %v", err)
	}
}

func TestAttachmentsNotForFailedDoc(t *testing.T) {
	tmp := t.TempDir()
	medoc.AttachDir = func(id string) string { return filepath.Join(tmp, id) }
	f := medoctest.New()
	f.FailOn["Doc.Save(1)"] = errors.New("Помилка збереження")
	res, e := run(t, f, `{"docs":[{"id":"P","kind":"primary","blank":"B","steps":[],"attachments":[{"name":"a.pdf","content":"`+b64("x")+`"}]}]}`)
	if e != nil {
		t.Fatal(e)
	}
	if res.Results[0].OK || strings.Contains(strings.Join(f.Log(), "|"), "AddAppendix") {
		t.Errorf("%+v %v", res.Results, f.Log())
	}
	if entries, _ := os.ReadDir(tmp); len(entries) != 0 {
		t.Errorf("files left: %v", entries)
	}
}

func TestAttachmentsValidation(t *testing.T) {
	big := base64.StdEncoding.EncodeToString(make([]byte, 12<<20))
	for name, js := range map[string]string{
		"report":     `{"docs":[{"id":"R","blank":"B","period":"2026-01-01","attachments":[{"name":"a.pdf","content":"eA=="}]}]}`,
		"no name":    `{"docs":[{"id":"P","kind":"primary","blank":"B","attachments":[{"name":" ","content":"eA=="}]}]}`,
		"bad base64": `{"docs":[{"id":"P","kind":"primary","blank":"B","attachments":[{"name":"a.pdf","content":"@@@"}]}]}`,
		"over 20 MB": `{"docs":[{"id":"P","kind":"primary","blank":"B","attachments":[{"name":"a.pdf","content":"` + big + `"},{"name":"b.pdf","content":"` + big + `"}]}]}`,
	} {
		var r medoc.PushRequest
		if err := json.Unmarshal([]byte(js), &r); err != nil {
			t.Fatal(err)
		}
		if e := r.Validate(); e == nil || e.Code != medoc.CodeBadRequest {
			t.Errorf("%s: want bad_request, got %v", name, e)
		} else if name == "over 20 MB" && !strings.Contains(e.Message, "20 МБ") {
			t.Errorf("%s: %s", name, e.Message)
		}
	}
	// One file of 12 MB per document is fine; data: URLs and line breaks are accepted.
	js := `{"docs":[{"id":"P","kind":"primary","blank":"B","attachments":[{"name":"a.pdf","content":"` + big + `"},` +
		`{"name":"b.txt","content":"data:text/plain;base64,eA\neA=="}]},` +
		`{"id":"Q","kind":"primary","blank":"B","attachments":[{"name":"a.pdf","content":"` + big + `"}]}]}`
	var r medoc.PushRequest
	if err := json.Unmarshal([]byte(js), &r); err != nil {
		t.Fatal(err)
	}
	if e := r.Validate(); e != nil {
		t.Errorf("valid: %v", e)
	}
}
