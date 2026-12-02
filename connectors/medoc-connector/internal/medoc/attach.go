package medoc

import (
	"encoding/base64"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"unicode"
	"unicode/utf8"
)

// Attachment is one element of "attachments" of a primary document (v1.2).
type Attachment struct {
	Name    string `json:"name"`
	Content string `json:"content"` // BASE64

	file string // file name written to disk (sanitised, ≤ AttachMaxName)
	data []byte
}

// Attachment limits of M.E.Doc.
const (
	AttachMaxTotal = 20 << 20 // per document
	AttachMaxName  = 50       // characters
)

// AppendixMessages are the non-zero codes of PrimaryDocs.AddAppendix.
var AppendixMessages = map[int]string{
	1: "немає ідентифікатора",
	2: "немає документа",
	3: "понад 50 вкладень",
	4: "задовге ім'я",
	5: "понад 20 МБ",
	6: "понад 50 вкладень (x32)",
}

// AttachDir is the temporary folder of a document's attachments
// (%TEMP%\HiveFirm\Medoc\<id>); replaceable in tests.
var AttachDir = func(id string) string {
	return filepath.Join(os.TempDir(), "HiveFirm", "Medoc", SafeFileName(id))
}

// SafeFileName replaces characters Windows does not allow in file names
// (and control characters) with "_", trims spaces and trailing dots.
func SafeFileName(s string) string {
	var b strings.Builder
	for _, r := range s {
		if r < 32 || r == unicode.ReplacementChar || strings.ContainsRune(`<>:"/\|?*`, r) {
			b.WriteByte('_')
			continue
		}
		b.WriteRune(r)
	}
	out := strings.TrimRight(strings.TrimSpace(b.String()), ". ")
	if out == "" {
		return "_"
	}
	switch strings.ToUpper(strings.TrimSuffix(out, filepath.Ext(out))) {
	case "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
		"LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9":
		return "_" + out
	}
	return out
}

// ShortenName limits a file name to max characters keeping its extension
// (an extension longer than half of max is treated as part of the name).
func ShortenName(name string, max int) string {
	if utf8.RuneCountInString(name) <= max {
		return name
	}
	ext := filepath.Ext(name)
	if utf8.RuneCountInString(ext) > max/2 {
		ext = ""
	}
	base := []rune(strings.TrimSuffix(name, ext))
	keep := max - utf8.RuneCountInString(ext)
	if keep > len(base) {
		keep = len(base)
	}
	return strings.TrimRight(string(base[:keep]), " .") + ext
}

// attachFileNames gives every attachment a distinct safe file name of at
// most AttachMaxName characters ("Акт.pdf", "Акт (2).pdf", …).
func attachFileNames(names []string) []string {
	out := make([]string, len(names))
	used := map[string]bool{}
	for i, n := range names {
		name := ShortenName(SafeFileName(n), AttachMaxName)
		for k := 2; used[strings.ToLower(name)]; k++ {
			ext := filepath.Ext(name)
			if utf8.RuneCountInString(ext) > AttachMaxName/2 {
				ext = ""
			}
			suffix := " (" + strconv.Itoa(k) + ")"
			base := ShortenName(strings.TrimSuffix(SafeFileName(n), ext), AttachMaxName-utf8.RuneCountInString(suffix+ext))
			name = base + suffix + ext
		}
		used[strings.ToLower(name)] = true
		out[i] = name
	}
	return out
}

// validateAttachments decodes BASE64 and checks the limits.
func validateAttachments(what string, kind string, atts []Attachment) *Error {
	if len(atts) == 0 {
		return nil
	}
	if kind != KindPrimary {
		return Errf(CodeBadRequest, "%sвкладення (attachments) можливі лише для kind \"primary\"", what)
	}
	total := 0
	names := make([]string, len(atts))
	for i := range atts {
		a := &atts[i]
		if strings.TrimSpace(a.Name) == "" {
			return Errf(CodeBadRequest, "%sвкладення №%d без назви", what, i+1)
		}
		data, err := decodeBase64(a.Content)
		if err != nil {
			return Errf(CodeBadRequest, "%sвкладення %s: неправильний BASE64 (%v)", what, a.Name, err)
		}
		total += len(data)
		if total > AttachMaxTotal {
			return Errf(CodeBadRequest, "%sвкладення разом понад %d МБ", what, AttachMaxTotal>>20)
		}
		a.data = data
		names[i] = a.Name
	}
	for i, n := range attachFileNames(names) {
		atts[i].file = n
	}
	return nil
}

func decodeBase64(s string) ([]byte, error) {
	s = strings.Map(func(r rune) rune {
		if r == '\n' || r == '\r' || r == ' ' || r == '\t' {
			return -1
		}
		return r
	}, s)
	if i := strings.Index(s, ";base64,"); i >= 0 && strings.HasPrefix(s, "data:") {
		s = s[i+len(";base64,"):] // data: URL
	}
	if b, err := base64.StdEncoding.DecodeString(s); err == nil {
		return b, nil
	}
	return base64.RawStdEncoding.DecodeString(strings.TrimRight(s, "="))
}

// addAttachments runs after Doc.Close(): writes the files into AttachDir(id),
// calls PrimaryDocs.AddAppendix(path, id, 0) for each in order and deletes
// the folder. Every problem is a warning (the document itself is saved).
func addAttachments(app App, s *session, d *PushDoc, l Logger) (warnings []string) {
	if len(d.Attachments) == 0 {
		return nil
	}
	dir := AttachDir(d.ID)
	_ = os.RemoveAll(dir)
	defer func() {
		if err := os.RemoveAll(dir); err != nil {
			logf(l, "attachments: remove %s: %v", dir, err)
		}
	}()
	if err := os.MkdirAll(dir, 0o700); err != nil {
		logf(l, "attachments: mkdir %s: %v", dir, err)
		return []string{"Вкладення не передано: " + err.Error()}
	}
	paths := make([]string, len(d.Attachments))
	for i, a := range d.Attachments {
		p := filepath.Join(dir, a.file)
		if err := os.WriteFile(p, a.data, 0o600); err != nil {
			logf(l, "attachments: write %s: %v", p, err)
			warnings = append(warnings, fmt.Sprintf("Вкладення %s: %v", a.Name, err))
			continue
		}
		paths[i] = p
	}
	pd, err := s.primaryDocs(app)
	if err != nil {
		logf(l, "attachments: GetPrimaryDocs: %v", err)
		return append(warnings, "Вкладення не передано: "+err.Error())
	}
	for i, a := range d.Attachments {
		if paths[i] == "" {
			continue
		}
		code, err := pd.AddAppendix(paths[i], d.ID, 0)
		if err != nil {
			logf(l, "AddAppendix(%s, %s): %v", paths[i], d.ID, err)
			warnings = append(warnings, fmt.Sprintf("Вкладення %s: %v", a.Name, err))
			continue
		}
		if code != 0 {
			logf(l, "AddAppendix(%s, %s) = %d", paths[i], d.ID, code)
			msg, ok := AppendixMessages[code]
			if !ok {
				msg = "невідомий код"
			}
			warnings = append(warnings, fmt.Sprintf("Вкладення %s: %s (код %d)", a.Name, msg, code))
		}
	}
	return warnings
}
