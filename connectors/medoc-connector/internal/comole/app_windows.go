//go:build windows

package comole

import (
	"errors"
	"fmt"
	"time"

	ole "github.com/go-ole/go-ole"

	"beeone_app/medoc-connector/internal/medoc"
)

// ProgID of the M.E.Doc automation object.
const ProgID = "MEDOC.ZApplication"

// InitThread is run once on the STA thread.
func InitThread() error {
	err := ole.CoInitializeEx(0, ole.COINIT_APARTMENTTHREADED)
	var oe *ole.OleError
	if err != nil && errors.As(err, &oe) && uint32(oe.Code()) == hrSFalse {
		return nil
	}
	return err
}

// NewApp is medoc.Factory: CreateObject("MEDOC.ZApplication").
func NewApp() (medoc.App, error) {
	clsid, err := ole.ClassIDFrom(ProgID)
	if err != nil {
		return nil, fmt.Errorf("CLSIDFromProgID(%s): %v: %w", ProgID, err, medoc.ErrNotFound)
	}
	unk, err := ole.CreateInstance(clsid, ole.IID_IUnknown)
	if err != nil {
		var oe *ole.OleError
		if errors.As(err, &oe) {
			switch uint32(oe.Code()) {
			case hrClassNotReg, hrInvalidClassStr:
				return nil, fmt.Errorf("CoCreateInstance(%s): %v: %w", ProgID, err, medoc.ErrNotFound)
			}
			return nil, &COMError{Op: "CreateObject(" + ProgID + ")", HR: uint32(oe.Code())}
		}
		return nil, err
	}
	disp, err := unk.QueryInterface(ole.IID_IDispatch)
	unk.Release()
	if err != nil {
		return nil, &COMError{Op: "CreateObject(" + ProgID + ")", Description: "MEDOC.ZApplication не підтримує IDispatch"}
	}
	return &app{d: disp}, nil
}

type app struct{ d *ole.IDispatch }

func (a *app) Release() {
	if a.d != nil {
		a.d.Release()
		a.d = nil
	}
}

func (a *app) GetPrgVersion() (string, error) {
	return callString(a.d, "App.GetPrgVersion", "GetPrgVersion")
}
func (a *app) GetCurrEdrpou() (string, error) {
	return callString(a.d, "App.GetCurrEdrpou", "GetCurrEdrpou")
}
func (a *app) GetCurrDept() (string, error) {
	return callString(a.d, "App.GetCurrDept", "GetCurrDept")
}
func (a *app) SeekOrg(edrpou, dept string) (int, error) {
	return callInt(a.d, "App.SeekOrg", "SeekOrg", aStr(edrpou), aStr(dept))
}

func (a *app) OpenOrCreateByExDocID(blank string, periodType int, period time.Time, id string) (medoc.Doc, error) {
	d, err := callObj(a.d, "App.OpenOrCreateByExDocID", "OpenOrCreateByExDocID",
		aStr(blank), aI4(int32(periodType)), aDate(medoc.OADate(period)), aMissing(), aStr(id), aI4(0))
	if err != nil {
		return nil, err
	}
	return &doc{d: d}, nil
}

func (a *app) GetDocStatus(id string) (int, error) {
	return callInt(a.d, "App.GetDocStatus", "GetDocStatus", aStr(id))
}
func (a *app) GetSendSTTByExDocID(id string) (int, error) {
	return callInt(a.d, "App.GetSendSTTByExDocID", "GetSendSTTByExDocID", aStr(id))
}
func (a *app) ShowDocument(id string) error {
	return call(a.d, "App.ShowDocument", "ShowDocument", flagGet, aStr(id))
}
func (a *app) MoveToTrash(id string) error {
	return call(a.d, "App.MoveToTrash", "MoveToTrash", flagGet, aStr(id))
}
func (a *app) GetDocSender() (medoc.Sender, error) {
	d, err := callObj(a.d, "App.GetDocSender", "GetDocSender")
	if err != nil {
		return nil, err
	}
	return &sender{d: d}, nil
}

func (a *app) GetPrimaryDocs() (medoc.PrimaryDocs, error) {
	d, err := callObj(a.d, "App.GetPrimaryDocs", "GetPrimaryDocs")
	if err != nil {
		return nil, err
	}
	return &primaryDocs{d: d}, nil
}
func (a *app) GetPacketDoc() (medoc.PacketDoc, error) {
	d, err := callObj(a.d, "App.GetPacketDoc", "GetPacketDoc")
	if err != nil {
		return nil, err
	}
	return &packetDoc{d: d}, nil
}
func (a *app) GetDocSigning() (medoc.DocSigning, error) {
	d, err := callObj(a.d, "App.GetDocSigning", "GetDocSigning")
	if err != nil {
		return nil, err
	}
	return &docSigning{d: d}, nil
}

func (a *app) OpenDocumentByCode(code int) (medoc.Doc, error) {
	d, err := callObj(a.d, fmt.Sprintf("App.OpenDocumentByCode(%d)", code), "OpenDocumentByCode", aI4(int32(code)))
	if err != nil {
		return nil, err
	}
	return &doc{d: d}, nil
}
func (a *app) OpenDocumentByExDocID(id string) (medoc.Doc, error) {
	d, err := callObj(a.d, "App.OpenDocumentByExDocID", "OpenDocumentByExDocID", aStr(id))
	if err != nil {
		return nil, err
	}
	return &doc{d: d}, nil
}

// releaser is embedded by the small wrappers.
type releaser struct{ d *ole.IDispatch }

func (r *releaser) Release() {
	if r.d != nil {
		r.d.Release()
		r.d = nil
	}
}

type primaryDocs struct{ releaser }

func (p *primaryDocs) OpenOrCreateDocument(org int, blank, number string, date time.Time, id string) (medoc.Doc, error) {
	num, dt := aMissing(), aMissing()
	if number != "" {
		num = aStr(number)
	}
	if !date.IsZero() {
		dt = aDate(medoc.OADate(date))
	}
	d, err := callObj(p.d, "PrimaryDocs.OpenOrCreateDocument", "OpenOrCreateDocument",
		aI4(int32(org)), aStr(blank), num, dt, aStr(id), aI4(0))
	if err != nil {
		return nil, err
	}
	return &doc{d: d}, nil
}
func (p *primaryDocs) GetTemplate(kind int, blank string) (string, error) {
	return callString(p.d, "PrimaryDocs.GetTemplate", "GetTemplate", aI4(int32(kind)), aStr(blank))
}

func (p *primaryDocs) GetPrimaryReestr(docType, move int, from, to time.Time) (medoc.Recordset, error) {
	d, err := callObj(p.d, "PrimaryDocs.GetPrimaryReestr", "GetPrimaryReestr",
		aI4(int32(docType)), aI4(int32(move)), aDate(medoc.OADate(from)), aDate(medoc.OADate(to)))
	if err != nil {
		return nil, err
	}
	return &recordset{d: d, label: "GetPrimaryReestr"}, nil
}
func (p *primaryDocs) AddAppendix(path, id string, flag int) (int, error) {
	return callInt(p.d, "PrimaryDocs.AddAppendix", "AddAppendix", aStr(path), aStr(id), aI4(int32(flag)))
}

type packetDoc struct{ releaser }

func (p *packetDoc) Add(parent, id string) (int, error) {
	return callInt(p.d, "PacketDoc.Add", "Add", aStr(parent), aStr(id))
}

type docSigning struct{ releaser }

func (s *docSigning) GetDocSign(code int, id string, flag int) (string, error) {
	return callString(s.d, "DocSigning.GetDocSign", "GetDocSign", aI4(int32(code)), aStr(id), aI4(int32(flag)))
}

type doc struct{ d *ole.IDispatch }

func (x *doc) Release() {
	if x.d != nil {
		x.d.Release()
		x.d = nil
	}
}
func (x *doc) DisableScripts() error {
	return call(x.d, "Doc.DisableScripts", "DisableScripts", flagGet)
}
func (x *doc) EnableScripts() error {
	return call(x.d, "Doc.EnableScripts", "EnableScripts", flagGet)
}
func (x *doc) DataSet(name string) (medoc.Recordset, error) {
	var (
		d   *ole.IDispatch
		err error
	)
	if name == "" {
		d, err = callObj(x.d, "Doc.DataSets()", "DataSets")
	} else {
		d, err = callObj(x.d, "Doc.DataSets("+name+")", "DataSets", aStr(name))
	}
	if err != nil {
		return nil, err
	}
	return &recordset{d: d, label: "DataSets(" + name + ")"}, nil
}
func (x *doc) Save(mode int) error {
	return call(x.d, "Doc.Save", "Save", flagGet, aI4(int32(mode)))
}
func (x *doc) Close() error { return call(x.d, "Doc.Close", "Close", flagGet) }

// CharCode fails (DISP_E_UNKNOWNNAME) when the document object has no such property.
func (x *doc) CharCode() (string, error) { return callString(x.d, "Doc.CharCode", "CharCode") }

type recordset struct {
	d      *ole.IDispatch
	label  string         // for messages: "DataSets(TAB1)", "GetPrimaryReestr"
	fields *ole.IDispatch // cached rs.Fields
	names  []string       // cached field names (Fields.Item(i).Name)
}

func (r *recordset) Release() {
	if r.fields != nil {
		r.fields.Release()
		r.fields = nil
	}
	if r.d != nil {
		r.d.Release()
		r.d = nil
	}
}

func (r *recordset) op(m string) string { return r.label + "." + m }

func (r *recordset) Edit() error   { return call(r.d, r.op("Edit"), "Edit", flagGet) }
func (r *recordset) Append() error { return call(r.d, r.op("Append"), "Append", flagGet) }
func (r *recordset) Post() error   { return call(r.d, r.op("Post"), "Post", flagGet) }

func (r *recordset) getFields() (*ole.IDispatch, error) {
	if r.fields == nil {
		f, err := callObj(r.d, r.op("Fields"), "Fields")
		if err != nil {
			return nil, err
		}
		r.fields = f
	}
	return r.fields, nil
}

func (r *recordset) SetField(name string, v medoc.Value) error {
	fields, err := r.getFields()
	if err != nil {
		return err
	}
	f, err := callObj(fields, r.op("Fields.Item("+name+")"), "Item", aStr(name))
	if err != nil {
		return &medoc.FieldNotFoundError{Field: name, Err: err}
	}
	defer f.Release()
	return call(f, r.op("Fields.Item("+name+").Value"), "Value", flagPut, aValue(v))
}

func (r *recordset) FieldNames() ([]string, error) {
	infos, err := r.fieldInfos(false)
	out := make([]string, len(infos))
	for i, f := range infos {
		out[i] = f.Name
	}
	return out, err
}

func (r *recordset) FieldInfos() ([]medoc.FieldInfo, error) { return r.fieldInfos(true) }

// fieldInfos walks Fields.Item(0..Count-1); withType also asks the field
// object for DataType, then Type (a missing property is not an error).
func (r *recordset) fieldInfos(withType bool) ([]medoc.FieldInfo, error) {
	fields, err := r.getFields()
	if err != nil {
		return nil, err
	}
	n, err := callInt(fields, r.op("Fields.Count"), "Count")
	if err != nil {
		return nil, err
	}
	out := make([]medoc.FieldInfo, 0, n)
	for i := 0; i < n; i++ {
		f, err := callObj(fields, r.op(fmt.Sprintf("Fields.Item(%d)", i)), "Item", aI4(int32(i)))
		if err != nil {
			return out, err
		}
		name, err := callString(f, r.op(fmt.Sprintf("Fields.Item(%d).Name", i)), "Name")
		if err != nil {
			f.Release()
			return out, err
		}
		info := medoc.FieldInfo{Name: name}
		if withType {
			for _, prop := range []string{"DataType", "Type"} {
				if t, err := callString(f, r.op(fmt.Sprintf("Fields.Item(%d).%s", i, prop)), prop); err == nil && t != "" {
					info.Type = t
					break
				}
			}
		}
		f.Release()
		out = append(out, info)
	}
	names := make([]string, len(out))
	for i, f := range out {
		names[i] = f.Name
	}
	r.names = names
	return out, nil
}

func (r *recordset) First() error { return call(r.d, r.op("First"), "First", flagGet) }
func (r *recordset) Next() error  { return call(r.d, r.op("Next"), "Next", flagGet) }
func (r *recordset) EOF() (bool, error) {
	return callBool(r.d, r.op("EOF"), "EOF")
}

// Values reads Fields.Item(i).Value of the current record for every field.
// Field names and the Fields collection are taken once per data set; the
// field object is asked anew for every record. A value that cannot be read
// becomes nil (the record is still returned).
func (r *recordset) Values() (medoc.Record, error) {
	if r.names == nil {
		if _, err := r.fieldInfos(false); err != nil {
			return nil, err
		}
	}
	fields, err := r.getFields()
	if err != nil {
		return nil, err
	}
	out := make(medoc.Record, len(r.names))
	for i, name := range r.names {
		out[i].Name = name
		f, err := callObj(fields, r.op(fmt.Sprintf("Fields.Item(%d)", i)), "Item", aI4(int32(i)))
		if err != nil {
			return nil, err
		}
		v, err := invoke(f, r.op("Fields.Item("+name+").Value"), "Value", flagGet)
		f.Release()
		if err != nil {
			continue
		}
		out[i].Value = variantValue(v)
		_ = ole.VariantClear(v)
	}
	return out, nil
}

type sender struct{ d *ole.IDispatch }

func (s *sender) Release() {
	if s.d != nil {
		s.d.Release()
		s.d = nil
	}
}
func (s *sender) Add(id string) error {
	return call(s.d, "Sender.Add", "Add", flagGet, aStr(id))
}
func (s *sender) Send(mode int) (int, error) {
	return callInt(s.d, "Sender.Send", "Send", aI4(int32(mode)))
}
