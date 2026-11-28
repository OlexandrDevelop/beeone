//go:build !linux && !windows

package discovery

// EnsureRNDIS: only Windows and Linux are supported (програма-каси.md «Відкриті питання»).
func EnsureRNDIS() (string, error) { return "", nil }
