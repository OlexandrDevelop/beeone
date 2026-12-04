package medoc_test

import (
	"encoding/json"
	"errors"
	"reflect"
	"strings"
	"testing"

	"hivefirm/medoc-connector/internal/medoc"
	"hivefirm/medoc-connector/internal/medoctest"
)

func parseReq(t *testing.T, js string) *medoc.PushRequest {
	t.Helper()
	var r medoc.PushRequest
	if err := json.Unmarshal([]byte(js), &r); err != nil {
		t.Fatalf("unmarshal: %v", err)
	}
	if e := r.Validate(); e != nil {
		t.Fatalf("validate: %v", e)
	}
	return &r
}

// run creates App like the server does (once per request), pushes, releases.
func run(t *testing.T, f *medoctest.Fake, js string) (*medoc.PushResult, *medoc.Error) {
	t.Helper()
	app, err := f.Factory()
	if err != nil {
		t.Fatal(err)
	}
	res, e := medoc.Push(app, parseReq(t, js), nil)
	app.Release()
	if n := f.Live(); n != 0 {
		t.Errorf("%d COM objects not released", n)
	}
	return res, e
}

func eqCalls(t *testing.T, got, want []string) {
	t.Helper()
	if !reflect.DeepEqual(got, want) {
		t.Errorf("calls differ\n got:\n  %s\nwant:\n  %s", strings.Join(got, "\n  "), strings.Join(want, "\n  "))
	}
}

// The example of the contract: header, TAB1 with 2 rows, header again.
const contractExample = `{
  "edrpou": "12345678", "dept": "",
  "docs": [{
    "id": "D1", "blank": "J1201016", "period": "2026-07-01",
    "steps": [
      {"dataset": "",     "rows": [{"N11": "", "N2_11": "15", "N2_1": "15"}]},
      {"dataset": "TAB1", "rows": [{"TAB1_A1": 1, "TAB1_A13": "Товар"}, {"TAB1_A1": 2}]},
      {"dataset": "",     "rows": [{"A5_7": 200.5, "A7_11": 1200.0, "SKIP": null, "HDATE": {"date": "2026-07-15"}, "FLAG": true}]}
    ]
  }],
  "send": 0, "open": false
}`

func TestPushContractSequence(t *testing.T) {
	f := medoctest.New()
	res, e := run(t, f, contractExample)
	if e != nil {
		t.Fatalf("push error: %v", e)
	}
	eqCalls(t, f.Log(), []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.GetCurrEdrpou()",
		"App.GetCurrDept()",
		"App.SeekOrg(12345678,)",
		"App.OpenOrCreateByExDocID(J1201016,0,2026-07-01,<missing>,D1,0)",
		"Doc.DisableScripts()",
		// header: Edit; Append; Post; fields; Post
		"Doc.DataSets()",
		"RS[].Edit()", "RS[].Append()", "RS[].Post()",
		`RS[].Fields.Item(N11).Value=""`,
		`RS[].Fields.Item(N2_11).Value="15"`,
		`RS[].Fields.Item(N2_1).Value="15"`,
		"RS[].Post()",
		// table: per row Edit; fields; Post; Append unless last
		"Doc.DataSets(TAB1)",
		"RS[TAB1].Edit()",
		"RS[TAB1].Fields.Item(TAB1_A1).Value=i4:1",
		`RS[TAB1].Fields.Item(TAB1_A13).Value="Товар"`,
		"RS[TAB1].Post()",
		"RS[TAB1].Append()",
		"RS[TAB1].Edit()",
		"RS[TAB1].Fields.Item(TAB1_A1).Value=i4:2",
		"RS[TAB1].Post()",
		// header again (null skipped; 1200.0 → int, 200.5 → double)
		"Doc.DataSets()",
		"RS[].Edit()", "RS[].Append()", "RS[].Post()",
		"RS[].Fields.Item(A5_7).Value=r8:200.5",
		"RS[].Fields.Item(A7_11).Value=i4:1200",
		"RS[].Fields.Item(HDATE).Value=date:2026-07-15",
		"RS[].Fields.Item(FLAG).Value=bool:true",
		"RS[].Post()",
		"Doc.EnableScripts()",
		"Doc.Save(1)",
		"Doc.Close()",
		"App.GetSendSTTByExDocID(D1)",
		"App.GetDocStatus(D1)",
	})
	if len(res.Results) != 1 || !res.Results[0].OK || res.Sent != 0 {
		t.Fatalf("results: %+v", res)
	}
	if r := res.Results[0]; r.SendStatus == nil || *r.SendStatus != 0 || r.DocStatus == nil || *r.DocStatus != 2 {
		t.Errorf("statuses: %+v", r)
	}
	b, _ := json.Marshal(res)
	if !strings.Contains(string(b), `"send_status":0`) || !strings.Contains(string(b), `"doc_status":2`) {
		t.Errorf("json: %s", b)
	}
}

func TestTableSingleRowNoAppendAndEmptyTable(t *testing.T) {
	f := medoctest.New()
	_, e := run(t, f, `{"docs":[{"id":"D","blank":"B","period":"2026-01-01","steps":[
		{"dataset":"TAB1","rows":[{"A":1}]},
		{"dataset":"TAB2","rows":[]}]}]}`)
	if e != nil {
		t.Fatal(e)
	}
	log := strings.Join(f.Log(), "|")
	if strings.Contains(log, "Append") {
		t.Errorf("unexpected Append: %s", log)
	}
	if !strings.Contains(log, "RS[TAB1].Edit()|RS[TAB1].Fields.Item(A).Value=i4:1|RS[TAB1].Post()|Doc.DataSets(TAB2)|Doc.EnableScripts()") {
		t.Errorf("sequence: %s", log)
	}
	// no edrpou → no firm check
	if strings.Contains(log, "GetCurrEdrpou") || strings.Contains(log, "SeekOrg") {
		t.Errorf("firm check without edrpou: %s", log)
	}
}

func TestMissingFieldIsWarning(t *testing.T) {
	f := medoctest.New()
	f.Fields = map[string][]string{"TAB1": {"TAB1_A1"}}
	res, e := run(t, f, `{"docs":[{"id":"D","blank":"B","period":"2026-01-01","steps":[
		{"dataset":"TAB1","rows":[{"TAB1_A1":1,"TAB1_A1322":"x"}]}]}]}`)
	if e != nil {
		t.Fatal(e)
	}
	r := res.Results[0]
	if !r.OK || len(r.Warnings) != 1 || !strings.HasPrefix(r.Warnings[0], "TAB1_A1322: ") {
		t.Fatalf("result: %+v", r)
	}
	log := strings.Join(f.Log(), "|")
	if !strings.Contains(log, "Doc.Save(1)") || strings.Contains(log, "MoveToTrash") {
		t.Errorf("sequence: %s", log)
	}
}

func TestErrorMovesToTrashAndContinues(t *testing.T) {
	for _, failing := range []string{
		"App.OpenOrCreateByExDocID(B,0,2026-01-01,<missing>,D1,0)", // step 3
		"RS[TAB1].Post()",                                   // step 5
		"RS[TAB1].Fields.Item(A).Value=i4:1",                // step 5, value put
		"Doc.EnableScripts()", "Doc.Save(1)", "Doc.Close()", // step 6
	} {
		t.Run(failing, func(t *testing.T) {
			f := medoctest.New()
			f.FailOnce[failing] = errors.New("Помилка M.E.Doc")
			res, e := run(t, f, `{"docs":[
				{"id":"D1","blank":"B","period":"2026-01-01","steps":[{"dataset":"TAB1","rows":[{"A":1}]}]},
				{"id":"D2","blank":"B","period":"2026-01-01","steps":[]}],"send":1}`)
			if e != nil {
				t.Fatal(e)
			}
			r1, r2 := res.Results[0], res.Results[1]
			if r1.OK || r1.Error != medoc.CodeMedocError || !strings.Contains(r1.Message, "Помилка M.E.Doc") {
				t.Errorf("D1: %+v", r1)
			}
			if !r2.OK {
				t.Errorf("D2: %+v", r2)
			}
			log := f.Log()
			idx := -1
			for i, c := range log {
				if c == failing {
					idx = i
					break
				}
			}
			if idx < 0 || idx+1 >= len(log) || log[idx+1] != "App.MoveToTrash(D1)" {
				t.Errorf("MoveToTrash must follow the failing call:\n%s", strings.Join(log, "\n"))
			}
			// only D2 is sent; no statuses for D1
			s := strings.Join(log, "|")
			if strings.Contains(s, "Sender.Add(D1)") || !strings.Contains(s, "Sender.Add(D2)|Sender.Send(1)") {
				t.Errorf("sender: %s", s)
			}
			if strings.Contains(s, "GetDocStatus(D1)") {
				t.Errorf("status for failed doc: %s", s)
			}
			if res.Sent != 1 {
				t.Errorf("sent=%d", res.Sent)
			}
		})
	}
}

func TestLicenceOnDisableScripts(t *testing.T) {
	f := medoctest.New()
	const text = "Не підключено можливість передачі даних між M.E.Doc та Вашою обліковою системою."
	f.FailOn["Doc.DisableScripts()"] = errors.New(text)
	res, e := run(t, f, `{"docs":[
		{"id":"D1","blank":"B","period":"2026-01-01","steps":[{"dataset":"","rows":[{"A":1}]}]},
		{"id":"D2","blank":"B","period":"2026-01-01","steps":[]}],"send":1,"open":true}`)
	if e == nil || e.Code != medoc.CodeLicence || e.Message != text {
		t.Fatalf("want licence, got %v", e)
	}
	eqCalls(t, f.Log(), []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.OpenOrCreateByExDocID(B,0,2026-01-01,<missing>,D1,0)",
		"Doc.DisableScripts()",
	})
	if len(res.Results) != 1 || res.Results[0].Error != medoc.CodeLicence {
		t.Errorf("results: %+v", res.Results)
	}
}

func TestFirmMismatch(t *testing.T) {
	f := medoctest.New()
	f.Edrpou, f.Dept = "87654321", "2"
	_, e := run(t, f, `{"edrpou":"12345678","dept":"","docs":[{"id":"D","blank":"B","period":"2026-01-01","steps":[]}]}`)
	if e == nil || e.Code != medoc.CodeFirmMismatch {
		t.Fatalf("want firm_mismatch, got %v", e)
	}
	want := "Підприємство відкрите в M.E.Doc (ЄДРПОУ 87654321, філія 2) не відповідає вибраному в HiveFirm (ЄДРПОУ 12345678, філія —)"
	if e.Message != want {
		t.Errorf("message:\n%s\n%s", e.Message, want)
	}
	for _, c := range f.Log() {
		if strings.Contains(c, "OpenOrCreate") || strings.Contains(c, "SeekOrg") {
			t.Errorf("must not continue: %s", c)
		}
	}
}

func TestFirmMatchNormalisation(t *testing.T) {
	f := medoctest.New()
	f.Edrpou, f.Dept = " 01234567 ", "0"
	_, e := run(t, f, `{"edrpou":"01234567","dept":"","docs":[{"id":"D","blank":"B","period":"2026-01-01","steps":[]}]}`)
	if e != nil {
		t.Fatalf("unexpected %v", e)
	}
}

func TestSendModesAndOpen(t *testing.T) {
	for send, mode := range map[int]string{1: "Sender.Send(1)", 2: "Sender.Send(0)"} {
		f := medoctest.New()
		f.SendResult = 2
		js := `{"docs":[{"id":"A","blank":"B","period":"2026-01-01","steps":[]},{"id":"C","blank":"B","period":"2026-01-01","steps":[]}],"open":true,"send":` + string(rune('0'+send)) + `}`
		res, e := run(t, f, js)
		if e != nil {
			t.Fatal(e)
		}
		log := f.Log()
		tail := log[len(log)-10:]
		eqCalls(t, tail, []string{
			"App.GetDocSender()", "Sender.Add(A)", "Sender.Add(C)", mode,
			"App.GetSendSTTByExDocID(A)", "App.GetDocStatus(A)",
			"App.GetSendSTTByExDocID(C)", "App.GetDocStatus(C)",
			"App.ShowDocument(A)", "App.ShowDocument(C)",
		})
		if log[len(log)-11] != "Doc.Close()" {
			t.Errorf("before sender: %s", log[len(log)-11])
		}
		if res.Sent != 2 || res.SendResult == nil || *res.SendResult != 2 {
			t.Errorf("send=%d: %+v", send, res)
		}
	}
}

func TestSendErrorKeepsResults(t *testing.T) {
	f := medoctest.New()
	f.FailOn["Sender.Send(1)"] = errors.New("немає підпису")
	res, e := run(t, f, `{"docs":[{"id":"A","blank":"B","period":"2026-01-01","steps":[]}],"send":1}`)
	if e != nil {
		t.Fatal(e)
	}
	if !res.Results[0].OK || res.Sent != 0 || res.SendError == nil || res.SendError.Message != "немає підпису" {
		t.Errorf("%+v", res)
	}
}

func TestValidate(t *testing.T) {
	for _, js := range []string{
		`{"docs":[]}`,
		`{"docs":[{"id":"","blank":"B","period":"2026-01-01"}]}`,
		`{"docs":[{"id":"A","blank":"","period":"2026-01-01"}]}`,
		`{"docs":[{"id":"A","blank":"B","period":"07.2026"}]}`,
		`{"docs":[{"id":"A","blank":"B","period":"2026-01-01"},{"id":"A","blank":"B","period":"2026-01-01"}]}`,
		`{"docs":[{"id":"A","blank":"B","period":"2026-01-01"}],"send":3}`,
	} {
		var r medoc.PushRequest
		if err := json.Unmarshal([]byte(js), &r); err != nil {
			t.Fatal(err)
		}
		if e := r.Validate(); e == nil || e.Code != medoc.CodeBadRequest {
			t.Errorf("%s: want bad_request, got %v", js, e)
		}
	}
}

func TestStatuses(t *testing.T) {
	f := medoctest.New()
	f.SendStatus, f.DocStatus = 9, 6
	f.FailOn["App.GetSendSTTByExDocID(X)"] = errors.New("нема")
	app, _ := f.Factory()
	defer app.Release()
	st := medoc.Statuses(app, []string{"A", "X"}, nil)
	if st["A"] == nil || st["A"].SendStatus != 9 || st["A"].DocStatus != 6 {
		t.Errorf("A: %+v", st["A"])
	}
	if v, ok := st["X"]; !ok || v != nil {
		t.Errorf("X: %v %v", v, ok)
	}
	b, _ := json.Marshal(st)
	if string(b) != `{"A":{"send_status":9,"doc_status":6},"X":null}` {
		t.Errorf("json %s", b)
	}
}

func TestFields(t *testing.T) {
	f := medoctest.New()
	f.Fields = map[string][]string{"": {"N11", "N2_1"}, "TAB1": {"TAB1_A1"}}
	medoc.NewTempID = func() string { return "hivefirm-fields-T" }
	app, _ := f.Factory()
	out, e := medoc.Fields(app, &medoc.FieldsRequest{Blank: "J1201016", Period: "2026-07-01", Datasets: []string{"", "TAB1"}}, nil)
	app.Release()
	if e != nil {
		t.Fatal(e)
	}
	if !reflect.DeepEqual(out, map[string][]string{"": {"N11", "N2_1"}, "TAB1": {"TAB1_A1"}}) {
		t.Errorf("%v", out)
	}
	eqCalls(t, f.Log(), []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.OpenOrCreateByExDocID(J1201016,0,2026-07-01,<missing>,hivefirm-fields-T,0)",
		"Doc.DataSets()", "RS[].Fields",
		"Doc.DataSets(TAB1)", "RS[TAB1].Fields",
		"Doc.Close()",
		"App.MoveToTrash(hivefirm-fields-T)",
	})
	if f.Live() != 0 {
		t.Errorf("leak %d", f.Live())
	}
}

func TestFromErrNotFound(t *testing.T) {
	f := medoctest.New()
	f.NotFound = true
	_, err := f.Factory()
	if e := medoc.FromErr(err); e.Code != medoc.CodeNotFound {
		t.Errorf("%v", e)
	}
}
