// Package medoc describes the M.E.Doc automation object (COM «MEDOC.ZApplication»)
// as Go interfaces and implements the connector protocol on top of them
// (push sequence of «Медова стиковка», statuses, field listing; v1.1: primary
// documents, report packets, period types, form calibration, templates).
//
// The real implementation lives in internal/comole (Windows only); tests use
// internal/medoctest, which records every call.
package medoc

import (
	"errors"
	"fmt"
	"time"
)

// App is MEDOC.ZApplication.
type App interface {
	GetPrgVersion() (string, error)
	GetCurrEdrpou() (string, error)
	GetCurrDept() (string, error)
	SeekOrg(edrpou, dept string) (int, error)
	// OpenOrCreateByExDocID calls
	// App.OpenOrCreateByExDocID(blank, periodType, period, <missing>, exDocID, 0).
	OpenOrCreateByExDocID(blank string, periodType int, period time.Time, exDocID string) (Doc, error)
	GetDocStatus(exDocID string) (int, error)
	GetSendSTTByExDocID(exDocID string) (int, error)
	ShowDocument(exDocID string) error
	MoveToTrash(exDocID string) error
	GetDocSender() (Sender, error)
	// GetPrimaryDocs is App.GetPrimaryDocs() (primary documents: invoices, acts …).
	GetPrimaryDocs() (PrimaryDocs, error)
	// GetPacketDoc is App.GetPacketDoc() (report packets: main document + annexes).
	GetPacketDoc() (PacketDoc, error)
	// GetDocSigning is App.GetDocSigning().
	GetDocSigning() (DocSigning, error)
	Release()
}

// PrimaryDocs is App.GetPrimaryDocs().
type PrimaryDocs interface {
	// OpenOrCreateDocument calls pd.OpenOrCreateDocument(orgID, blank,
	// number|<missing>, date(VT_DATE)|<missing>, exDocID, 0); number == "" and
	// date.IsZero() mean a missing parameter.
	OpenOrCreateDocument(orgID int, blank, number string, date time.Time, exDocID string) (Doc, error)
	// GetTemplate is pd.GetTemplate(kind, blank): XML description of the blank.
	GetTemplate(kind int, blank string) (string, error)
	Release()
}

// PacketDoc is App.GetPacketDoc().
type PacketDoc interface {
	// Add is packet.Add(parent, child): 0 — added; 1 — parent is not a main
	// document; 2 — annex not defined for the packet; 3 — cannot be added.
	Add(parentExDocID, exDocID string) (int, error)
	Release()
}

// DocSigning is App.GetDocSigning().
type DocSigning interface {
	// GetDocSign is GetDocSign(mode, exDocID, flag); returns BASE64 text.
	GetDocSign(mode int, exDocID string, flag int) (string, error)
	Release()
}

// Doc is a document returned by OpenOrCreateByExDocID.
type Doc interface {
	DisableScripts() error
	EnableScripts() error
	// DataSet returns Doc.DataSets() for name == "" and Doc.DataSets(name) otherwise.
	DataSet(name string) (Recordset, error)
	Save(mode int) error
	Close() error
	Release()
}

// Recordset is a data set of a document (header or table).
type Recordset interface {
	Edit() error
	Append() error
	Post() error
	// SetField does Fields.Item(name).Value = v. If Fields.Item(name) fails the
	// error must be a *FieldNotFoundError.
	SetField(name string, v Value) error
	// FieldNames returns Fields.Item(i).Name for i in 0..Fields.Count-1.
	FieldNames() ([]string, error)
	// FieldInfos is FieldNames with the field type when the field object has
	// one (DataType, else Type; errors there are ignored → Type "").
	FieldInfos() ([]FieldInfo, error)
	Release()
}

// FieldInfo describes one field of a data set.
type FieldInfo struct {
	Name string
	Type string
}

// Sender is App.GetDocSender().
type Sender interface {
	Add(exDocID string) error
	Send(mode int) (int, error)
	Release()
}

// Factory creates App (CreateObject("MEDOC.ZApplication")).
type Factory func() (App, error)

// ErrNotFound is returned (wrapped) by a Factory when the COM class is not
// registered, i.e. M.E.Doc is not installed.
var ErrNotFound = errors.New("M.E.Doc не встановлено на цьому комп'ютері (COM-клас MEDOC.ZApplication не зареєстрований)")

// FieldNotFoundError is returned by Recordset.SetField when the blank has no
// such field (exception on Fields.Item).
type FieldNotFoundError struct {
	Field string
	Err   error
}

func (e *FieldNotFoundError) Error() string {
	if e.Err == nil {
		return e.Field + ": поля немає в бланку"
	}
	return e.Field + ": " + e.Err.Error()
}

func (e *FieldNotFoundError) Unwrap() error { return e.Err }

// Error codes of the connector protocol.
const (
	CodeOriginDenied = "origin_denied"
	CodeNotFound     = "medoc_not_found"
	CodeMedocError   = "medoc_error"
	CodeLicence      = "licence"
	CodeFirmMismatch = "firm_mismatch"
	CodeBadRequest   = "bad_request"

	// Not in the contract list: HTTP-level answers for unknown paths/methods.
	CodeNoSuchPath = "not_found"
	CodeMethod     = "method_not_allowed"
)

// Error is a protocol error: {"ok": false, "error": Code, "message": Message}.
type Error struct {
	Code    string
	Message string
}

func (e *Error) Error() string { return e.Code + ": " + e.Message }

// Errf builds an *Error.
func Errf(code, format string, a ...any) *Error {
	return &Error{Code: code, Message: fmt.Sprintf(format, a...)}
}

// FromErr maps a backend error to a protocol error.
func FromErr(err error) *Error {
	if err == nil {
		return nil
	}
	var pe *Error
	if errors.As(err, &pe) {
		return pe
	}
	if errors.Is(err, ErrNotFound) {
		return &Error{Code: CodeNotFound, Message: ErrNotFound.Error()}
	}
	return &Error{Code: CodeMedocError, Message: err.Error()}
}
