package journal

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMaskingAndBuffer(t *testing.T) {
	dir := t.TempDir()
	j, err := Open(dir, "s")
	if err != nil {
		t.Fatal(err)
	}
	j.Secrets = func() []string { return []string{"agent-key-123456"} }
	j.Info("x", "header Authorization: Digest username=\"1\", response=\"abc\"", map[string]any{
		"password": "p", "device_password": "p2", "nested": []any{map[string]any{"X-HiveFirm-Agent-Key": "k"}},
		"text": "key agent-key-123456 inside", "operator": 1,
	})
	j.Close()
	raw, _ := os.ReadFile(filepath.Join(dir, "journal.log"))
	for _, secret := range []string{`"p"`, "p2", `"k"`, "agent-key-123456", "response=", "username="} {
		if strings.Contains(string(raw), secret) {
			t.Fatalf("%s in %s", secret, raw)
		}
	}
	// undelivered events survive a restart; Ack moves the cursor
	j, _ = Open(dir, "s")
	j.Info("y", "", nil)
	if got := j.Pending(10); len(got) != 2 || got[0].Seq != 1 || got[1].Seq != 2 {
		t.Fatalf("pending %v", got)
	}
	j.Ack(1)
	j.Close()
	j, _ = Open(dir, "s")
	if got := j.Pending(10); len(got) != 1 || got[0].Event != "y" {
		t.Fatalf("after ack %v", got)
	}
}

func TestRing(t *testing.T) {
	dir := t.TempDir()
	j, _ := Open(dir, "s")
	big := strings.Repeat("x", 64<<10)
	for i := 0; i < 200; i++ { // ~12.8 MB
		j.Info("big", big, nil)
	}
	j.Close()
	total := int64(0)
	for _, n := range []string{"journal.log", "journal.1.log"} {
		if info, err := os.Stat(filepath.Join(dir, n)); err == nil {
			total += info.Size()
		}
	}
	if total > MaxBytes {
		t.Fatalf("ring is %d bytes", total)
	}
	if n := j.PendingCount(); n == 0 || n >= 200 {
		t.Fatalf("pending %d: the oldest must be dropped beyond 10 MB", n)
	}
}
