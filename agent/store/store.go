// Package store keeps the state of the cash program in the profile of the OS user (0600 files).
//
// The program key and the operator password live only here; they never go to the journal.
package store

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sync"
)

// Device is the last found and accepted fiscal device.
type Device struct {
	Address      string `json:"address,omitempty"`
	Serial       string `json:"serial,omitempty"`
	Model        string `json:"model,omitempty"`
	FiscalNumber string `json:"fiscal_number,omitempty"`
	Operator     int    `json:"operator,omitempty"`
	Password     string `json:"password,omitempty"`
	HasCreds     bool   `json:"has_creds,omitempty"`
}

// Config is the persistent state of the program.
type Config struct {
	AgentID  string   `json:"agent_id"`
	Key      string   `json:"key,omitempty"`
	Site     string   `json:"site,omitempty"`
	Sessions []string `json:"sessions,omitempty"` // SHA-256 of the session keys of the pages
	Device   Device   `json:"device"`
}

// Store is a JSON file with atomic replacement.
type Store struct {
	Dir  string
	mu   sync.Mutex
	conf Config
}

// UUID returns a random UUID v4.
func UUID() string {
	b := make([]byte, 16)
	rand.Read(b)
	b[6] = b[6]&0x0f | 0x40
	b[8] = b[8]&0x3f | 0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", b[0:4], b[4:6], b[6:8], b[8:10], b[10:])
}

// Token returns a random URL-safe secret.
func Token() string {
	b := make([]byte, 32)
	rand.Read(b)
	return hex.EncodeToString(b)
}

// Hash is the SHA-256 hex of a secret.
func Hash(s string) string {
	sum := sha256.Sum256([]byte(s))
	return hex.EncodeToString(sum[:])
}

// Open loads (or creates) the store in dir.
func Open(dir string) (*Store, error) {
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, err
	}
	s := &Store{Dir: dir}
	data, err := os.ReadFile(s.path())
	if err == nil {
		if err := json.Unmarshal(data, &s.conf); err != nil {
			return nil, fmt.Errorf("store: %w", err)
		}
	} else if !os.IsNotExist(err) {
		return nil, err
	}
	if s.conf.AgentID == "" {
		s.conf.AgentID = UUID()
		if err := s.saveLocked(); err != nil {
			return nil, err
		}
	}
	return s, nil
}

func (s *Store) path() string { return filepath.Join(s.Dir, "config.json") }

// Get returns a copy of the configuration.
func (s *Store) Get() Config {
	s.mu.Lock()
	defer s.mu.Unlock()
	c := s.conf
	c.Sessions = append([]string(nil), s.conf.Sessions...)
	return c
}

// Update changes the configuration under the lock and saves it.
func (s *Store) Update(fn func(*Config)) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	fn(&s.conf)
	return s.saveLocked()
}

func (s *Store) saveLocked() error {
	return WriteFile(s.path(), s.conf)
}

// WriteFile writes JSON atomically with mode 0600.
func WriteFile(path string, value any) error {
	data, err := json.MarshalIndent(value, "", " ")
	if err != nil {
		return err
	}
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, data, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// ReadFile reads JSON written by WriteFile; a missing file leaves value unchanged.
func ReadFile(path string, value any) error {
	data, err := os.ReadFile(path)
	if os.IsNotExist(err) {
		return nil
	}
	if err != nil {
		return err
	}
	return json.Unmarshal(data, value)
}

// ValidSession tells whether the session key was issued by this program.
func (s *Store) ValidSession(key string) bool {
	if key == "" {
		return false
	}
	h := Hash(key)
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.conf.Key == "" {
		return false
	}
	for _, v := range s.conf.Sessions {
		if v == h {
			return true
		}
	}
	return false
}
