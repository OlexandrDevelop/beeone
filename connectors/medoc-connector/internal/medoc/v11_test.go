package medoc_test

import (
	"encoding/json"
	"errors"
	"reflect"
	"strings"
	"testing"

	"beeone_app/medoc-connector/internal/medoc"
	"beeone_app/medoc-connector/internal/medoctest"
)

func TestReportPeriodType(t *testing.T) {
	f := medoctest.New()
	_, e := run(t, f, `{"docs":[{"id":"R","blank":"J0200126","period":"2026-07-01","period_type":10,"kind":"report","steps":[]}]}`)
	if e != nil {
		t.Fatal(e)
	}
	if !hasCall(f.Log(), "App.OpenOrCreateByExDocID(J0200126,10,2026-07-01,<missing>,R,0)") {
		t.Errorf("calls: %v", f.Log())
	}
}

func TestPrimaryCreate(t *testing.T) {
	f := medoctest.New()
	res, e := run(t, f, `{"edrpou":"12345678","dept":"","docs":[
		{"id":"P1","kind":"primary","blank":"1С82ВН","number":"15","date":"2026-09-15","steps":[{"dataset":"","rows":[{"N":1}]}]},
		{"id":"P2","kind":"primary","blank":"1С82АВР","period":"2026-09-01","steps":[]}]}`)
	if e != nil {
		t.Fatal(e)
	}
	eqCalls(t, f.Log(), []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.GetCurrEdrpou()",
		"App.GetCurrDept()",
		"App.SeekOrg(12345678,)",
		"App.GetPrimaryDocs()",
		"PD.OpenOrCreateDocument(7,1С82ВН,15,2026-09-15,P1,0)",
		"Doc.DisableScripts()",
		"Doc.DataSets()",
		"RS[].Edit()", "RS[].Append()", "RS[].Post()",
		"RS[].Fields.Item(N).Value=i4:1",
		"RS[].Post()",
		"Doc.EnableScripts()", "Doc.Save(1)", "Doc.Close()",
		// PrimaryDocs is taken once per request; number/date missing
		"PD.OpenOrCreateDocument(7,1С82АВР,<missing>,<missing>,P2,0)",
		"Doc.DisableScripts()",
		"Doc.EnableScripts()", "Doc.Save(1)", "Doc.Close()",
		"App.GetSendSTTByExDocID(P1)", "App.GetDocStatus(P1)",
		"App.GetSendSTTByExDocID(P2)", "App.GetDocStatus(P2)",
	})
	if !res.Results[0].OK || !res.Results[1].OK {
		t.Errorf("%+v", res.Results)
	}
}

func TestPrimaryWithoutEdrpouUsesOpenCompany(t *testing.T) {
	f := medoctest.New()
	f.Edrpou, f.Dept = " 01234567 ", "2"
	_, e := run(t, f, `{"docs":[{"id":"P","kind":"primary","blank":"1С82ВН","steps":[]}]}`)
	if e != nil {
		t.Fatal(e)
	}
	log := f.Log()
	eqCalls(t, log[:6], []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.GetCurrEdrpou()", "App.GetCurrDept()", "App.SeekOrg(01234567,2)",
		"App.GetPrimaryDocs()", "PD.OpenOrCreateDocument(7,1С82ВН,<missing>,<missing>,P,0)",
	})
}

func TestPrimaryOrgNotFound(t *testing.T) {
	f := medoctest.New()
	f.Org = 0
	res, e := run(t, f, `{"edrpou":"12345678","docs":[
		{"id":"R","blank":"B","period":"2026-01-01","steps":[]},
		{"id":"P","kind":"primary","blank":"1С82ВН","steps":[]}]}`)
	if e == nil || e.Code != medoc.CodeFirmMismatch || !strings.Contains(e.Message, "SeekOrg") {
		t.Fatalf("want firm_mismatch, got %v", e)
	}
	if len(res.Results) != 0 {
		t.Errorf("%+v", res.Results)
	}
	for _, c := range f.Log() {
		if strings.Contains(c, "OpenOrCreate") {
			t.Errorf("must not open documents: %s", c)
		}
	}
}

func TestPacketAddAfterClose(t *testing.T) {
	f := medoctest.New()
	f.PacketCodes = map[string]int{"A2": 2}
	f.FailOn["App.OpenOrCreateByExDocID(F0200126,0,2026-07-01,<missing>,A3,0)"] = errors.New("немає бланка")
	res, e := run(t, f, `{"docs":[
		{"id":"M","blank":"J0200126","period":"2026-07-01","steps":[]},
		{"id":"A1","blank":"J0200126","period":"2026-07-01","parent":"M","steps":[]},
		{"id":"A2","blank":"J0215401","period":"2026-07-01","parent":"M","steps":[]},
		{"id":"A3","blank":"F0200126","period":"2026-07-01","parent":"M","steps":[]}]}`)
	if e != nil {
		t.Fatal(e)
	}
	eqCalls(t, f.Log()[:19], []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.OpenOrCreateByExDocID(J0200126,0,2026-07-01,<missing>,M,0)",
		"Doc.DisableScripts()", "Doc.EnableScripts()", "Doc.Save(1)", "Doc.Close()",
		"App.OpenOrCreateByExDocID(J0200126,0,2026-07-01,<missing>,A1,0)",
		"Doc.DisableScripts()", "Doc.EnableScripts()", "Doc.Save(1)", "Doc.Close()",
		"App.GetPacketDoc()", "Packet.Add(M,A1)",
		"App.OpenOrCreateByExDocID(J0215401,0,2026-07-01,<missing>,A2,0)",
		"Doc.DisableScripts()", "Doc.EnableScripts()", "Doc.Save(1)", "Doc.Close()",
		"Packet.Add(M,A2)", // one PacketDoc per request
	})
	s := strings.Join(f.Log(), "|")
	if strings.Contains(s, "Packet.Add(M,A3)") || !strings.Contains(s, "OpenOrCreateByExDocID(F0200126,0,2026-07-01,<missing>,A3,0)|App.MoveToTrash(A3)") {
		t.Errorf("failed annex: %s", s)
	}
	r := res.Results
	if !r[1].OK || len(r[1].Warnings) != 0 {
		t.Errorf("A1: %+v", r[1])
	}
	if !r[2].OK || len(r[2].Warnings) != 1 || r[2].Warnings[0] != "Пакет M: додаток не визначений для пакету (код 2)" {
		t.Errorf("A2: %+v", r[2])
	}
	if r[3].OK {
		t.Errorf("A3: %+v", r[3])
	}
}

func TestPacketAddExceptionIsWarning(t *testing.T) {
	f := medoctest.New()
	f.FailOn["Packet.Add(M,A)"] = errors.New("пакет зайнятий")
	res, e := run(t, f, `{"docs":[{"id":"A","blank":"B","period":"2026-07-01","parent":"M","steps":[]}],"send":1}`)
	if e != nil {
		t.Fatal(e)
	}
	r := res.Results[0]
	if !r.OK || len(r.Warnings) != 1 || !strings.Contains(r.Warnings[0], "пакет зайнятий") || res.Sent != 1 {
		t.Errorf("%+v %+v", r, res)
	}
}

func TestValidateV11(t *testing.T) {
	for _, js := range []string{
		`{"docs":[{"id":"A","blank":"B","period":"2026-01-01","kind":"other"}]}`,
		`{"docs":[{"id":"A","blank":"B","period":"2026-01-01","period_type":5}]}`,
		`{"docs":[{"id":"A","blank":"B","kind":"primary","period_type":10}]}`,
		`{"docs":[{"id":"A","blank":"B","period":"2026-01-01","number":"1"}]}`,
		`{"docs":[{"id":"A","blank":"B","kind":"primary","date":"15.09.2026"}]}`,
		`{"docs":[{"id":"A","blank":"B","period":"2026-01-01","parent":"A"}]}`,
		`{"docs":[{"id":"A","blank":"B","period":"2026-01-01","parent":"M"},{"id":"M","blank":"B","period":"2026-01-01"}]}`,
	} {
		var r medoc.PushRequest
		if err := json.Unmarshal([]byte(js), &r); err != nil {
			t.Fatal(err)
		}
		if e := r.Validate(); e == nil || e.Code != medoc.CodeBadRequest {
			t.Errorf("%s: want bad_request, got %v", js, e)
		}
	}
	for _, js := range []string{
		`{"docs":[{"id":"P","blank":"B","kind":"primary"}]}`,
		`{"docs":[{"id":"M","blank":"B","period":"2026-01-01","period_type":30},{"id":"A","blank":"B","period":"2026-01-01","parent":"M"}]}`,
		`{"docs":[{"id":"A","blank":"B","period":"2026-01-01","parent":"earlier-request"}]}`,
	} {
		var r medoc.PushRequest
		if err := json.Unmarshal([]byte(js), &r); err != nil {
			t.Fatal(err)
		}
		if e := r.Validate(); e != nil {
			t.Errorf("%s: %v", js, e)
		}
	}
}

func calibrate(t *testing.T, f *medoctest.Fake, req medoc.CalibrateRequest) (*medoc.CalibrateResult, *medoc.Error) {
	t.Helper()
	medoc.NewCalID = func(blank string) string { return "HFCAL-" + blank + "-T" }
	app, err := f.Factory()
	if err != nil {
		t.Fatal(err)
	}
	res, e := medoc.Calibrate(app, &req, nil)
	app.Release()
	if n := f.Live(); n != 0 {
		t.Errorf("%d COM objects not released", n)
	}
	return res, e
}

func TestCalibrateSequence(t *testing.T) {
	f := medoctest.New()
	f.Fields = map[string][]string{"": {"N1", "HD"}, "TAB1": {"A"}}
	f.Reject = map[string][]medoc.Kind{"HD": {medoc.KindInt, medoc.KindString}}
	f.Types = map[string]string{"HD": "9"}
	res, e := calibrate(t, f, medoc.CalibrateRequest{Blank: "B", Period: "2026-09-01"})
	if e != nil {
		t.Fatal(e)
	}
	eqCalls(t, f.Log(), []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.OpenOrCreateByExDocID(B,0,2026-09-01,<missing>,HFCAL-B-T,0)",
		"Doc.DisableScripts()",
		"Doc.DataSets()", "RS[].Fields",
		"RS[].Edit()", "RS[].Append()", "RS[].Post()",
		"RS[].Fields.Item(N1).Value=i4:900001",
		"RS[].Fields.Item(HD).Value=i4:900002", // rejected
		`RS[].Fields.Item(HD).Value="Z2"`,      // rejected
		"RS[].Fields.Item(HD).Value=date:2001-01-03",
		"RS[].Post()",
		"Doc.DataSets(TAB1)", "RS[TAB1].Fields",
		"RS[TAB1].Edit()",
		"RS[TAB1].Fields.Item(A).Value=i4:900003",
		"RS[TAB1].Post()", "RS[TAB1].Append()", "RS[TAB1].Edit()",
		"RS[TAB1].Fields.Item(A).Value=i4:950003",
		"RS[TAB1].Post()",
		// TAB2..TAB4 have no fields: 3 misses → stop
		"Doc.DataSets(TAB2)", "RS[TAB2].Fields",
		"Doc.DataSets(TAB3)", "RS[TAB3].Fields",
		"Doc.DataSets(TAB4)", "RS[TAB4].Fields",
		"Doc.EnableScripts()", "Doc.Save(1)", "Doc.Close()",
		"App.GetDocSigning()",
		"Signing.GetDocSign(0,HFCAL-B-T,1)",
		"App.MoveToTrash(HFCAL-B-T)",
	})
	want := []medoc.CalField{
		{Dataset: "", Name: "N1", Marker: "900001", Kind: "number", Row: 1},
		{Dataset: "", Name: "HD", Marker: "2001-01-03", Kind: "date", Row: 1, Type: "9"},
		{Dataset: "TAB1", Name: "A", Marker: "900003", Kind: "number", Row: 1},
		{Dataset: "TAB1", Name: "A", Marker: "950003", Kind: "number", Row: 2},
	}
	if !reflect.DeepEqual(res.Fields, want) {
		t.Errorf("fields:\n%+v\n%+v", res.Fields, want)
	}
	if res.XML != f.SignXML || res.Blank != "B" || len(res.Skipped) != 0 || len(res.Warnings) != 0 {
		t.Errorf("%+v", res)
	}
	b, _ := json.Marshal(res)
	if !strings.Contains(string(b), `{"dataset":"","name":"N1","marker":"900001","kind":"number","row":1}`) {
		t.Errorf("json %s", b)
	}
}

func TestCalibrateFallbacksSkipsAndGaps(t *testing.T) {
	f := medoctest.New()
	f.Fields = map[string][]string{"": {"S"}, "TAB1": {"X", "D"}, "TAB3": {"Q"}, "TAB6": {"R"}, "TAB10": {"never"}}
	f.Reject = map[string][]medoc.Kind{
		"S": {medoc.KindInt},
		"D": {medoc.KindInt, medoc.KindString},
		"X": {medoc.KindInt, medoc.KindString, medoc.KindDate},
	}
	f.FailOn["Doc.DataSets(TAB2)"] = errors.New("Таблиця TAB2 не існує") // exception = missing
	res, e := calibrate(t, f, medoc.CalibrateRequest{Blank: "B", Period: "2026-09-01", PeriodType: 10})
	if e != nil {
		t.Fatal(e)
	}
	got := map[string]string{}
	for _, c := range res.Fields {
		got[c.Dataset+"."+c.Name+"#"+string(rune('0'+c.Row))] = c.Kind + ":" + c.Marker
	}
	wantF := map[string]string{
		".S#1":     "string:Z1",
		"TAB1.D#1": "date:2001-01-04",
		"TAB1.D#2": "date:2137-11-27", // 2001-01-01 + 50003 days
		"TAB3.Q#1": "number:900004",
		"TAB3.Q#2": "number:950004",
		"TAB6.R#1": "number:900005", // TAB4, TAB5 missing: 2 misses only
		"TAB6.R#2": "number:950005",
	}
	if !reflect.DeepEqual(got, wantF) {
		t.Errorf("fields:\n%v\n%v", got, wantF)
	}
	if !reflect.DeepEqual(res.Skipped, []string{"TAB1.X"}) {
		t.Errorf("skipped %v", res.Skipped)
	}
	s := strings.Join(f.Log(), "|")
	if !strings.Contains(s, "App.OpenOrCreateByExDocID(B,10,2026-09-01,") {
		t.Errorf("period_type: %s", s)
	}
	if !strings.Contains(s, "Doc.DataSets(TAB9)") || strings.Contains(s, "Doc.DataSets(TAB10)") {
		t.Errorf("must stop after TAB7..TAB9 missing: %s", s)
	}
	if !strings.Contains(s, `RS[].Fields.Item(S).Value=i4:900001|RS[].Fields.Item(S).Value="Z1"|RS[].Post()`) {
		t.Errorf("string fallback: %s", s)
	}
}

func TestCalibratePostFailureIsWarning(t *testing.T) {
	f := medoctest.New()
	f.Fields = map[string][]string{"": {"N"}, "TAB1": {"A"}}
	f.FailOnce["RS[TAB1].Post()"] = errors.New("Поле TAB1_A13 обов'язкове")
	res, e := calibrate(t, f, medoc.CalibrateRequest{Blank: "B", Period: "2026-09-01"})
	if e != nil {
		t.Fatal(e)
	}
	if len(res.Warnings) != 1 || res.Warnings[0] != "TAB1: Поле TAB1_A13 обов'язкове" {
		t.Errorf("warnings %v", res.Warnings)
	}
	log := f.Log()
	if log[len(log)-1] != "App.MoveToTrash(HFCAL-B-T)" {
		t.Errorf("last %s", log[len(log)-1])
	}
}

func TestCalibrateAlwaysTrashes(t *testing.T) {
	for failing, code := range map[string]string{
		"App.OpenOrCreateByExDocID(B,0,2026-09-01,<missing>,HFCAL-B-T,0)": medoc.CodeMedocError,
		"Doc.DisableScripts()":              medoc.CodeLicence,
		"Doc.DataSets()":                    medoc.CodeMedocError,
		"Doc.Save(1)":                       medoc.CodeMedocError,
		"Doc.Close()":                       medoc.CodeMedocError,
		"App.GetDocSigning()":               medoc.CodeMedocError,
		"Signing.GetDocSign(0,HFCAL-B-T,1)": medoc.CodeMedocError,
	} {
		t.Run(failing, func(t *testing.T) {
			f := medoctest.New()
			f.Fields = map[string][]string{"": {"N"}}
			f.FailOn[failing] = errors.New("Помилка M.E.Doc")
			_, e := calibrate(t, f, medoc.CalibrateRequest{Blank: "B", Period: "2026-09-01"})
			if e == nil || e.Code != code || e.Message != "Помилка M.E.Doc" {
				t.Errorf("want %s, got %v", code, e)
			}
			log := f.Log()
			if log[len(log)-1] != "App.MoveToTrash(HFCAL-B-T)" {
				t.Errorf("MoveToTrash must be last:\n%s", strings.Join(log, "\n"))
			}
			closes := strings.Count(strings.Join(log, "|"), "Doc.Close()")
			opened := !strings.HasPrefix(failing, "App.OpenOrCreate")
			if opened && closes != 1 || !opened && closes != 0 {
				t.Errorf("Doc.Close() x%d:\n%s", closes, strings.Join(log, "\n"))
			}
		})
	}
}

func TestCalibratePrimary(t *testing.T) {
	f := medoctest.New()
	f.Fields = map[string][]string{"": {"N"}}
	_, e := calibrate(t, f, medoc.CalibrateRequest{Blank: "1С82ВН", Kind: "primary", Edrpou: "12345678"})
	if e != nil {
		t.Fatal(e)
	}
	eqCalls(t, f.Log()[:7], []string{
		"CreateObject(MEDOC.ZApplication)",
		"App.GetCurrEdrpou()", "App.GetCurrDept()", "App.SeekOrg(12345678,)",
		"App.GetPrimaryDocs()",
		"PD.OpenOrCreateDocument(7,1С82ВН,<missing>,<missing>,HFCAL-1С82ВН-T,0)",
		"Doc.DisableScripts()",
	})
	if _, e := calibrate(t, medoctest.New(), medoc.CalibrateRequest{Blank: "B", Kind: "report"}); e == nil || e.Code != medoc.CodeBadRequest {
		t.Errorf("report without period: %v", e)
	}
}

func TestTemplate(t *testing.T) {
	f := medoctest.New()
	app, _ := f.Factory()
	xml, e := medoc.Template(app, "1С82ВН", nil)
	app.Release()
	if e != nil || xml != f.Template {
		t.Fatalf("%q %v", xml, e)
	}
	eqCalls(t, f.Log(), []string{"CreateObject(MEDOC.ZApplication)", "App.GetPrimaryDocs()", "PD.GetTemplate(7,1С82ВН)"})
	if f.Live() != 0 {
		t.Errorf("leak %d", f.Live())
	}
	app, _ = f.Factory()
	defer app.Release()
	if _, e := medoc.Template(app, " ", nil); e == nil || e.Code != medoc.CodeBadRequest {
		t.Errorf("%v", e)
	}
}

func hasCall(list []string, s string) bool {
	for _, x := range list {
		if x == s {
			return true
		}
	}
	return false
}
