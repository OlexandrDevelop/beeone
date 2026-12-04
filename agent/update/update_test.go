package update

import (
	"os"
	"path/filepath"
	"testing"
)

// The published .deb of build.sh carries the program.
func TestExtractDeb(t *testing.T) {
	debs, _ := filepath.Glob("../../beeone_app/public/agent/HiveFirm-Kasa-*.deb")
	if len(debs) == 0 {
		t.Skip("build.sh has not run")
	}
	data, _ := os.ReadFile(debs[0])
	bin, err := ExtractDeb(data)
	if err != nil || len(bin) < 4 || string(bin[:4]) != "\x7fELF" {
		t.Fatal(err)
	}
	if _, err := ExtractDeb([]byte("nope")); err == nil {
		t.Fatal("not a deb")
	}
}
