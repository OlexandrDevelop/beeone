package server

import (
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"sync"
)

// Config is config.json in %LOCALAPPDATA%\HiveFirm\Medoc.
type Config struct {
	AllowedOrigins []string `json:"allowed_origins"`
	DeniedOrigins  []string `json:"denied_origins"`
	MedocDir       string   `json:"medoc_dir"`

	mu   sync.Mutex
	path string
}

// LoadConfig reads path; a missing file gives an empty config.
func LoadConfig(path string) (*Config, error) {
	c := &Config{path: path}
	b, err := os.ReadFile(path)
	if errors.Is(err, fs.ErrNotExist) {
		return c, nil
	}
	if err != nil {
		return c, err
	}
	if err := json.Unmarshal(b, c); err != nil {
		return c, err
	}
	return c, nil
}

// NormOrigin lowercases scheme/host and drops a trailing slash.
func NormOrigin(o string) string {
	return strings.TrimRight(strings.ToLower(strings.TrimSpace(o)), "/")
}

func contains(list []string, o string) bool {
	for _, x := range list {
		if NormOrigin(x) == o {
			return true
		}
	}
	return false
}

// Decision returns +1 allowed, -1 denied, 0 unknown.
func (c *Config) Decision(origin string) int {
	c.mu.Lock()
	defer c.mu.Unlock()
	o := NormOrigin(origin)
	switch {
	case contains(c.AllowedOrigins, o):
		return 1
	case contains(c.DeniedOrigins, o):
		return -1
	}
	return 0
}

// Remember stores the user's answer and saves the file.
func (c *Config) Remember(origin string, allow bool) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	o := NormOrigin(origin)
	drop := func(list []string) []string {
		out := list[:0:0]
		for _, x := range list {
			if NormOrigin(x) != o {
				out = append(out, x)
			}
		}
		return out
	}
	c.AllowedOrigins = drop(c.AllowedOrigins)
	c.DeniedOrigins = drop(c.DeniedOrigins)
	if allow {
		c.AllowedOrigins = append(c.AllowedOrigins, o)
	} else {
		c.DeniedOrigins = append(c.DeniedOrigins, o)
	}
	return c.saveLocked()
}

// GetMedocDir returns medoc_dir.
func (c *Config) GetMedocDir() string {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.MedocDir
}

func (c *Config) saveLocked() error {
	if c.path == "" {
		return nil
	}
	if c.AllowedOrigins == nil {
		c.AllowedOrigins = []string{}
	}
	if c.DeniedOrigins == nil {
		c.DeniedOrigins = []string{}
	}
	b, err := json.MarshalIndent(c, "", "  ")
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(c.path), 0o755); err != nil {
		return err
	}
	tmp := c.path + ".tmp"
	if err := os.WriteFile(tmp, b, 0o644); err != nil {
		return err
	}
	return os.Rename(tmp, c.path)
}
