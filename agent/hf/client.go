// Package hf calls the server methods of the cash program (ROZ-306, beeone_app.retail.agent.*).
//
// Contract (tasks/роздріб/ROZ-306): pairing_token → pair(token, agent_id, version, os, host) returns
// {agent_id, key}; afterwards the headers X-HiveFirm-Agent-ID / X-HiveFirm-Agent-Key authenticate the
// program for heartbeat, register_device, update_device, write and nothing else.
package hf

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// APIError is a refusal of the server.
type APIError struct {
	Status  int
	Type    string
	Message string
}

func (e *APIError) Error() string {
	return fmt.Sprintf("HiveFirm %d %s: %s", e.Status, e.Type, e.Message)
}

// Offline tells whether the error means «the server is not reachable» (retry later).
func Offline(err error) bool {
	var api *APIError
	if errors.As(err, &api) {
		return api.Status >= 500 || api.Status == 0
	}
	return err != nil
}

// Client of one HiveFirm site.
type Client struct {
	Site    string
	AgentID string
	Key     string
	HTTP    *http.Client
}

// New returns a client of the site (scheme://host[:port]).
func New(site, agentID, key string) *Client {
	return &Client{Site: strings.TrimRight(site, "/"), AgentID: agentID, Key: key, HTTP: &http.Client{Timeout: 20 * time.Second}}
}

func (c *Client) call(ctx context.Context, method string, args map[string]any, auth bool) (json.RawMessage, error) {
	body, _ := json.Marshal(args)
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.Site+"/api/method/"+method, bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json")
	if auth {
		req.Header.Set("X-HiveFirm-Agent-ID", c.AgentID)
		req.Header.Set("X-HiveFirm-Agent-Key", c.Key)
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(io.LimitReader(resp.Body, 64<<20))
	if err != nil {
		return nil, err
	}
	var out struct {
		Message        json.RawMessage `json:"message"`
		ExcType        string          `json:"exc_type"`
		Exception      string          `json:"exception"`
		ServerMessages string          `json:"_server_messages"`
	}
	json.Unmarshal(data, &out)
	if resp.StatusCode != http.StatusOK {
		return nil, &APIError{Status: resp.StatusCode, Type: out.ExcType, Message: serverMessage(out.ServerMessages, out.Exception)}
	}
	return out.Message, nil
}

// serverMessage extracts the text of frappe's _server_messages (a JSON list of JSON objects).
func serverMessage(messages, exception string) string {
	var list []string
	if json.Unmarshal([]byte(messages), &list) == nil {
		var texts []string
		for _, item := range list {
			var m struct {
				Message string `json:"message"`
			}
			if json.Unmarshal([]byte(item), &m) == nil && m.Message != "" {
				texts = append(texts, m.Message)
			}
		}
		if len(texts) > 0 {
			return strings.Join(texts, "; ")
		}
	}
	if i := strings.Index(exception, ": "); i >= 0 {
		return exception[i+2:]
	}
	return exception
}

// Pair exchanges the one-time pairing token for the program key.
func (c *Client) Pair(ctx context.Context, token, version, osName, host string) (string, error) {
	raw, err := c.call(ctx, "beeone_app.retail.agent.pair", map[string]any{
		"token": token, "agent_id": c.AgentID, "version": version, "os": osName, "host": host,
	}, false)
	if err != nil {
		return "", err
	}
	var out struct {
		AgentID string `json:"agent_id"`
		Key     string `json:"key"`
	}
	if err := json.Unmarshal(raw, &out); err != nil || out.Key == "" {
		return "", errors.New("HiveFirm: pair returned no key")
	}
	c.Key = out.Key
	return out.Key, nil
}

// Heartbeat reports the version of the program and returns the version of the server.
func (c *Client) Heartbeat(ctx context.Context, version string) (string, error) {
	raw, err := c.call(ctx, "beeone_app.retail.agent.heartbeat", map[string]any{"version": version}, true)
	if err != nil {
		return "", err
	}
	var out struct {
		Version string `json:"version"`
	}
	json.Unmarshal(raw, &out)
	return out.Version, nil
}

// DeviceInfo is register_device.info.
type DeviceInfo struct {
	Model        string  `json:"model"`
	Serial       string  `json:"serial"`
	FiscalNumber string  `json:"fiscal_number,omitempty"`
	Address      string  `json:"address"`
	Operator     int     `json:"operator"`
	Password     *string `json:"password,omitempty"`
}

// RegisterDevice creates or updates the MG fiscal device of the register of the program.
func (c *Client) RegisterDevice(ctx context.Context, info DeviceInfo) (string, error) {
	raw, err := c.call(ctx, "beeone_app.retail.agent.register_device", map[string]any{"info": info}, true)
	if err != nil {
		return "", err
	}
	var out struct {
		FiscalDevice string `json:"fiscal_device"`
	}
	json.Unmarshal(raw, &out)
	return out.FiscalDevice, nil
}

// Write sends a batch of journal events; the server returns {written, rejected}.
func (c *Client) Write(ctx context.Context, events any, versions, client string) error {
	_, err := c.call(ctx, "beeone_app.retail.agent.write", map[string]any{"events": events, "versions": versions, "client": client}, true)
	return err
}

// Installer downloads the installer of the server version for the OS (windows, linux, linux-appimage).
func (c *Client) Installer(ctx context.Context, osName string) ([]byte, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, c.Site+"/api/method/beeone_app.retail.agent.installer?os="+url.QueryEscape(osName), nil)
	if err != nil {
		return nil, err
	}
	client := &http.Client{Timeout: 5 * time.Minute}
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(io.LimitReader(resp.Body, 512<<20))
	if err != nil {
		return nil, err
	}
	if resp.StatusCode != http.StatusOK {
		return nil, &APIError{Status: resp.StatusCode, Message: "installer"}
	}
	return data, nil
}
