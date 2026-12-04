//go:build !windows

// Package comole is the real M.E.Doc backend (Windows only). On other systems
// it reports that M.E.Doc is not installed, so the connector can be run for
// HTTP-level debugging.
package comole

import (
	"fmt"

	"beeone_app/medoc-connector/internal/medoc"
)

// InitThread is a no-op outside Windows.
func InitThread() error { return nil }

// NewApp always fails with medoc.ErrNotFound outside Windows.
func NewApp() (medoc.App, error) {
	return nil, fmt.Errorf("COM недоступний на цій ОС: %w", medoc.ErrNotFound)
}
