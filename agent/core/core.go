// Package core is the cash program: the device, the server, the journal and the commands of the page.
//
// Source: docs/роздріб/програма-каси.md (Автопошук, Автентифікація, Автореєстрація, Команди програми,
// Журнал і діагностика, Поведінка при помилці) and the MG section of фіскальні-пристрої.md.
package core

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"time"

	"beeone_app/agent/discovery"
	"beeone_app/agent/hf"
	"beeone_app/agent/journal"
	"beeone_app/agent/mg"
	"beeone_app/agent/store"
)

// Texts for the cashier.
const (
	MsgNotFound     = "Касовий апарат не знайдено: перевірте, що він увімкнений і кабель USB підключений"
	MsgCredentials  = "Введіть номер і пароль оператора апарата"
	MsgNotPaired    = "Сторінку не сполучено з програмою каси"
	MsgLost         = "Зв'язок з апаратом перервано. Перед повтором програма перевірить останній чек апарата"
	MsgOtherDevice  = "Завдання призначене іншому апарату"
	MsgBadTask      = "Неприпустиме завдання для апарата"
	MsgChoose       = "Знайдено кілька апаратів: виберіть апарат за заводським номером"
	MsgWrongCreds   = "Неправильний номер або пароль оператора апарата"
	MsgNoDrawer     = "Апарат не має процедури відкриття грошової скриньки"
	MsgServer       = "Сервер HiveFirm недоступний"
	MsgPrintBlocked = "Друк неможливий: апарат не у фіскальному режимі або має помилку"
)

// Error is a refusal of a command with a text for the cashier.
type Error struct {
	Status  int            `json:"-"`
	Code    string         `json:"error"`
	Message string         `json:"message"`
	Extra   map[string]any `json:"-"`
}

func (e *Error) Error() string { return e.Code + ": " + e.Message }

func fail(status int, code, message string) *Error {
	return &Error{Status: status, Code: code, Message: message}
}

// Options of the program.
type Options struct {
	Version           string
	DataDir           string
	Site              string
	Finder            *discovery.Finder
	FlushInterval     time.Duration
	HeartbeatInterval time.Duration
	DeviceTimeout     time.Duration
	AutoUpdate        bool
	// Update installs the installer of the server version and restarts the program.
	Update func(ctx context.Context, c *hf.Client) error
}

// Core is the running program.
type Core struct {
	Opt     Options
	Store   *store.Store
	J       *journal.Journal
	OS      string
	Host    string
	Session string
	// Broadcast sends an event to the pages (WebSocket /v1/events).
	Broadcast func(map[string]any)

	mu            sync.Mutex
	device        *discovery.Device
	found         []discovery.Device
	lastSearch    *discovery.Result
	needCreds     bool
	choose        bool
	serverVersion string
	updating      bool

	fiscal   sync.Mutex
	fisc     fiscalState
	fiscPath string
}

type fiscalState struct {
	// Inflight: sent to the device without a known answer (task_id → first comment C).
	Inflight map[string]string `json:"inflight"`
	// Results: completed answers by task_id, the newest last.
	Results []cached `json:"results"`
}

type cached struct {
	TaskID string         `json:"task_id"`
	Answer map[string]any `json:"answer"`
}

// OSName is the OS of the contract of pair: windows or linux.
func OSName() string {
	if runtime.GOOS == "windows" {
		return "windows"
	}
	return "linux"
}

// New opens the store and the journal.
func New(opt Options) (*Core, error) {
	st, err := store.Open(opt.DataDir)
	if err != nil {
		return nil, err
	}
	host, _ := os.Hostname()
	c := &Core{Opt: opt, Store: st, OS: OSName(), Host: host, Session: store.UUID(), Broadcast: func(map[string]any) {}}
	c.J, err = journal.Open(opt.DataDir, c.Session)
	if err != nil {
		return nil, err
	}
	c.J.Secrets = func() []string {
		conf := c.Store.Get()
		return []string{conf.Key, conf.Device.Password}
	}
	if opt.Site != "" && st.Get().Site == "" {
		st.Update(func(conf *store.Config) { conf.Site = strings.TrimRight(opt.Site, "/") })
	}
	c.fisc = fiscalState{Inflight: map[string]string{}}
	c.fiscPath = filepath.Join(opt.DataDir, "fiscal.json")
	store.ReadFile(c.fiscPath, &c.fisc)
	if c.fisc.Inflight == nil {
		c.fisc.Inflight = map[string]string{}
	}
	if opt.Finder != nil {
		opt.Finder.Credentials = c.credentials
		opt.Finder.OnExchange = c.logExchange
	}
	return c, nil
}

// Versions is the «versions» field of the journal.
func (c *Core) Versions() string {
	return fmt.Sprintf("HiveFirm Kasa %s; %s/%s", c.Opt.Version, runtime.GOOS, runtime.GOARCH)
}

func (c *Core) server() *hf.Client {
	conf := c.Store.Get()
	if conf.Site == "" || conf.Key == "" {
		return nil
	}
	return hf.New(conf.Site, conf.AgentID, conf.Key)
}

// logExchange writes one request to the device: method, resource, duration, HTTP code, body.
func (c *Core) logExchange(ex mg.Exchange) {
	data := map[string]any{"method": ex.Method, "resource": ex.Resource, "status": ex.Status}
	var body any
	if json.Unmarshal([]byte(ex.Body), &body) == nil {
		data["body"] = body
	} else if ex.Body != "" && ex.Status != 401 {
		data["body"] = ex.Body
	}
	level := "info"
	if ex.Err != "" {
		level, data["error"] = "warning", ex.Err
	}
	c.J.Add(level, "agent.device_request", ex.Method+" "+ex.Resource, data, ex.Duration)
}

// credentials: the value of the device of the register; operator 1 with the empty password; the factory
// passwords of operator 1. The password of «service» is never used.
func (c *Core) credentials() []mg.Credentials {
	conf := c.Store.Get()
	var out []mg.Credentials
	seen := map[mg.Credentials]bool{}
	add := func(cr mg.Credentials) {
		if !seen[cr] {
			seen[cr] = true
			out = append(out, cr)
		}
	}
	if conf.Device.HasCreds && conf.Device.Operator > 0 {
		add(mg.Credentials{Operator: conf.Device.Operator, Password: conf.Device.Password})
	}
	add(mg.Credentials{Operator: 1})
	for _, p := range mg.FactoryPasswords {
		add(mg.Credentials{Operator: 1, Password: p})
	}
	return out
}

// Start writes agent.start and starts the background work.
func (c *Core) Start(ctx context.Context) {
	conf := c.Store.Get()
	c.J.Info("agent.start", "Програма каси запущена", map[string]any{"version": c.Opt.Version, "os": runtime.GOOS, "arch": runtime.GOARCH,
		"host": c.Host, "agent_id": conf.AgentID, "paired": conf.Key != "", "site": conf.Site})
	go c.sender(ctx)
	go c.heartbeat(ctx)
	go func() {
		c.Discover(ctx)
	}()
}

// sender delivers the journal in batches; without the server the events stay in the ring file.
func (c *Core) sender(ctx context.Context) {
	interval := c.Opt.FlushInterval
	if interval <= 0 {
		interval = 5 * time.Second
	}
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
		}
		c.Flush(ctx)
	}
}

// Flush sends the undelivered events; false when the server is not reachable.
func (c *Core) Flush(ctx context.Context) bool {
	srv := c.server()
	if srv == nil {
		return false
	}
	for {
		batch := c.J.Pending(journal.Batch)
		if len(batch) == 0 {
			return true
		}
		cctx, cancel := context.WithTimeout(ctx, 20*time.Second)
		err := srv.Write(cctx, batch, c.Versions(), c.Host)
		cancel()
		var api *hf.APIError
		if err != nil && (hf.Offline(err) || (errors.As(err, &api) && (api.Status == 401 || api.Status == 403))) {
			return false
		}
		// Delivered, or refused as a whole for its content: never resent endlessly.
		c.J.Ack(batch[len(batch)-1].Seq)
	}
}

func (c *Core) heartbeat(ctx context.Context) {
	interval := c.Opt.HeartbeatInterval
	if interval <= 0 {
		interval = time.Minute
	}
	for {
		if srv := c.server(); srv != nil {
			cctx, cancel := context.WithTimeout(ctx, 20*time.Second)
			version, err := srv.Heartbeat(cctx, c.Opt.Version)
			cancel()
			if err == nil && version != "" {
				c.NoteServerVersion(version)
			}
		}
		select {
		case <-ctx.Done():
			return
		case <-time.After(interval):
		}
	}
}

// NoteServerVersion is the version of the server passed by the page or the heartbeat.
func (c *Core) NoteServerVersion(version string) {
	version = strings.TrimSpace(version)
	if version == "" {
		return
	}
	c.mu.Lock()
	c.serverVersion = version
	c.mu.Unlock()
	if c.Opt.AutoUpdate && Newer(version, c.Opt.Version) {
		go c.tryUpdate(context.Background())
	}
}

// Newer compares dotted numeric versions: a > b.
func Newer(a, b string) bool {
	pa, pb := strings.Split(a, "."), strings.Split(b, ".")
	for i := 0; i < len(pa) || i < len(pb); i++ {
		var x, y int
		if i < len(pa) {
			fmt.Sscan(pa[i], &x)
		}
		if i < len(pb) {
			fmt.Sscan(pb[i], &y)
		}
		if x != y {
			return x > y
		}
	}
	return false
}

// tryUpdate installs the new version between receipts: never during a fiscal operation and never
// while a receipt was sent without a known answer.
func (c *Core) tryUpdate(ctx context.Context) {
	c.mu.Lock()
	if c.updating || c.Opt.Update == nil {
		c.mu.Unlock()
		return
	}
	c.updating = true
	target := c.serverVersion
	c.mu.Unlock()
	defer func() {
		c.mu.Lock()
		c.updating = false
		c.mu.Unlock()
	}()
	for {
		c.fiscal.Lock()
		idle := len(c.fisc.Inflight) == 0
		if idle {
			break
		}
		c.fiscal.Unlock()
		time.Sleep(2 * time.Second)
	}
	defer c.fiscal.Unlock()
	srv := c.server()
	if srv == nil {
		srv = hf.New(c.Store.Get().Site, "", "")
	}
	c.J.Info("agent.update", "Оновлення програми каси", map[string]any{"from": c.Opt.Version, "to": target})
	c.Flush(ctx)
	if err := c.Opt.Update(ctx, srv); err != nil {
		c.J.Error("agent.update", "Оновлення не вдалося: "+err.Error(), map[string]any{"from": c.Opt.Version, "to": target})
	}
}

// ---------------------------------------------------------------- pairing

// Pair exchanges the pairing token of the page for the program key and returns a session key.
// The site is the origin of the page; once paired, the program serves only that site.
func (c *Core) Pair(ctx context.Context, token, origin string) (string, error) {
	conf := c.Store.Get()
	site := strings.TrimRight(origin, "/")
	if site == "" {
		site = conf.Site
	}
	if site == "" || (conf.Site != "" && conf.Site != site) {
		return "", fail(http.StatusForbidden, "origin", "Програма каси сполучена з іншим сайтом")
	}
	agentID := conf.AgentID
	if conf.Key != "" {
		// The server binds one record to one agent_id: a new pairing is a new program record.
		agentID = store.UUID()
	}
	srv := hf.New(site, agentID, "")
	cctx, cancel := context.WithTimeout(ctx, 20*time.Second)
	key, err := srv.Pair(cctx, token, c.Opt.Version, c.OS, c.Host)
	cancel()
	if err != nil {
		c.J.Warn("agent.pair", "Сполучення не вдалося: "+err.Error(), map[string]any{"site": site})
		var api *hf.APIError
		if errors.As(err, &api) && api.Status < 500 {
			return "", fail(http.StatusForbidden, "pair", api.Message)
		}
		return "", fail(http.StatusBadGateway, "server", MsgServer)
	}
	session := store.Token()
	c.Store.Update(func(conf *store.Config) {
		conf.AgentID, conf.Key, conf.Site = agentID, key, site
		conf.Sessions = []string{store.Hash(session)}
	})
	c.J.Info("agent.pair", "Програму каси сполучено", map[string]any{"site": site, "agent_id": agentID})
	go func() {
		c.Flush(context.Background())
		c.mu.Lock()
		dev := c.device
		c.mu.Unlock()
		if dev != nil && !dev.AuthRequired {
			c.register(context.Background(), *dev, nil)
		}
	}()
	return session, nil
}

// ---------------------------------------------------------------- the device

// DiscoverResult is the answer of the command discover.
type DiscoverResult struct {
	Device              *discovery.Device   `json:"device"`
	Found               []discovery.Device  `json:"found"`
	Checked             []discovery.Checked `json:"checked"`
	CredentialsRequired bool                `json:"credentials_required"`
	ChoiceRequired      bool                `json:"choice_required"`
	Message             string              `json:"message,omitempty"`
}

// Discover runs А2 and registers the chosen device in HiveFirm.
func (c *Core) Discover(ctx context.Context) DiscoverResult {
	conf := c.Store.Get()
	start := time.Now()
	res := c.Opt.Finder.Find(ctx, conf.Device.Address)
	out := DiscoverResult{Found: res.Found, Checked: res.Checked}
	dev, single := discovery.Choose(res.Found, conf.Device.Serial)
	found := dev.Address != ""
	data := map[string]any{"checked": res.Checked, "found": len(res.Found)}
	if res.RNDIS != "" {
		data["rndis"] = res.RNDIS
	}
	c.mu.Lock()
	c.lastSearch, c.found = &res, res.Found
	if found {
		c.device = &dev
		out.Device = &dev
		c.needCreds, c.choose = dev.AuthRequired, !single
	} else {
		c.device, c.needCreds, c.choose = nil, false, false
	}
	out.CredentialsRequired, out.ChoiceRequired = c.needCreds, c.choose
	c.mu.Unlock()
	switch {
	case !found:
		out.Message = MsgNotFound
		c.J.Add("warning", "agent.discover", MsgNotFound, data, time.Since(start))
	case dev.AuthRequired:
		out.Message = MsgCredentials
		data["address"] = dev.Address
		c.J.Add("warning", "agent.discover", "Апарат знайдено, заводські значення оператора не підійшли", data, time.Since(start))
	default:
		data["address"], data["serial"], data["model"] = dev.Address, dev.Serial, dev.Model
		if !single {
			out.Message = MsgChoose
		}
		c.J.Add("info", "agent.discover", "Апарат знайдено: "+dev.Address, data, time.Since(start))
		c.J.Info("agent.device_selected", "Вибрано апарат "+dev.Serial, map[string]any{"address": dev.Address, "serial": dev.Serial, "choice_required": !single})
		c.accept(ctx, dev, nil)
	}
	c.Broadcast(map[string]any{"type": "device", "device": out.Device, "credentials_required": out.CredentialsRequired, "choice_required": out.ChoiceRequired})
	return out
}

// accept stores the working device locally and registers it in HiveFirm.
func (c *Core) accept(ctx context.Context, dev discovery.Device, password *string) {
	prev := c.Store.Get().Device
	c.Store.Update(func(conf *store.Config) {
		conf.Device = store.Device{Address: dev.Address, Serial: dev.Serial, Model: dev.Model, FiscalNumber: dev.FiscalNumber,
			Operator: dev.Creds.Operator, Password: dev.Creds.Password, HasCreds: true}
	})
	if prev.Address != dev.Address || prev.Serial != dev.Serial || prev.Operator != dev.Creds.Operator || prev.Password != dev.Creds.Password || password != nil {
		pw := dev.Creds.Password
		c.register(ctx, dev, &pw)
	} else {
		c.register(ctx, dev, nil)
	}
}

// register creates or updates the MG fiscal device of the register (beeone_app.retail.agent.register_device).
func (c *Core) register(ctx context.Context, dev discovery.Device, password *string) error {
	srv := c.server()
	if srv == nil {
		return nil
	}
	if password == nil {
		pw := dev.Creds.Password
		password = &pw
	}
	info := hf.DeviceInfo{Model: dev.Model, Serial: dev.Serial, FiscalNumber: dev.FiscalNumber, Address: dev.Address,
		Operator: dev.Creds.Operator, Password: password}
	cctx, cancel := context.WithTimeout(ctx, 20*time.Second)
	name, err := srv.RegisterDevice(cctx, info)
	cancel()
	if err != nil {
		c.J.Error("agent.register_device", "Пристрій не зареєстровано: "+err.Error(), map[string]any{"serial": dev.Serial, "address": dev.Address})
		return err
	}
	c.J.Info("agent.register_device", "Фіскальний пристрій зареєстровано", map[string]any{"serial": dev.Serial, "address": dev.Address, "fiscal_device": name})
	return nil
}

// SetCredentials is the answer of the cashier when the factory values did not fit.
func (c *Core) SetCredentials(ctx context.Context, operator int, password string) (*discovery.Device, error) {
	if operator < 1 || operator > 99 {
		return nil, fail(http.StatusBadRequest, "operator", "Номер оператора апарата має бути від 1 до 99")
	}
	c.mu.Lock()
	dev := c.device
	c.mu.Unlock()
	if dev == nil {
		return nil, fail(http.StatusNotFound, "not_found", MsgNotFound)
	}
	cr := mg.Credentials{Operator: operator, Password: password}
	client := c.client(dev.Address, cr)
	cctx, cancel := context.WithTimeout(ctx, c.timeout())
	st, err := client.GetState(cctx)
	cancel()
	if err != nil {
		c.J.Warn("agent.credentials", MsgWrongCreds, map[string]any{"address": dev.Address, "operator": operator})
		if errors.Is(err, mg.ErrUnauthorized) {
			return nil, fail(http.StatusForbidden, "credentials", MsgWrongCreds)
		}
		return nil, fail(http.StatusBadGateway, "device", err.Error())
	}
	found := discovery.Device{Address: dev.Address, Model: st.Model(), Serial: st.Serial(), State: st, Creds: cr}
	fctx, cancel := context.WithTimeout(ctx, c.timeout())
	found.FiscalNumber = client.FiscalNumber(fctx, found.Serial)
	cancel()
	c.mu.Lock()
	c.device, c.needCreds = &found, false
	c.mu.Unlock()
	c.J.Info("agent.credentials", "Оператора апарата підібрано", map[string]any{"address": dev.Address, "operator": operator, "serial": found.Serial})
	c.accept(ctx, found, &password)
	c.Broadcast(map[string]any{"type": "device", "device": found})
	return &found, nil
}

// Select chooses one of several found devices by serial number.
func (c *Core) Select(ctx context.Context, serial string) (*discovery.Device, error) {
	c.mu.Lock()
	var dev *discovery.Device
	for i := range c.found {
		if c.found[i].Serial == serial && serial != "" {
			d := c.found[i]
			dev = &d
		}
	}
	if dev != nil {
		c.device, c.choose, c.needCreds = dev, false, dev.AuthRequired
	}
	c.mu.Unlock()
	if dev == nil {
		return nil, fail(http.StatusNotFound, "not_found", MsgNotFound)
	}
	c.J.Info("agent.device_selected", "Касир вибрав апарат "+serial, map[string]any{"address": dev.Address, "serial": serial})
	if !dev.AuthRequired {
		c.accept(ctx, *dev, nil)
	}
	return dev, nil
}

func (c *Core) timeout() time.Duration {
	if c.Opt.DeviceTimeout > 0 {
		return c.Opt.DeviceTimeout
	}
	return 30 * time.Second
}

func (c *Core) client(address string, cr mg.Credentials) *mg.Client {
	cl := mg.New(address, cr, c.timeout())
	cl.OnExchange = c.logExchange
	return cl
}

// current returns the device ready for commands, searching again when there is none.
func (c *Core) current(ctx context.Context) (*discovery.Device, *mg.Client, error) {
	c.mu.Lock()
	dev := c.device
	need := c.needCreds
	c.mu.Unlock()
	if dev == nil {
		c.Discover(ctx)
		c.mu.Lock()
		dev, need = c.device, c.needCreds
		c.mu.Unlock()
	}
	if dev == nil {
		return nil, nil, fail(http.StatusNotFound, "not_found", MsgNotFound)
	}
	if need {
		return nil, nil, fail(http.StatusUnauthorized, "credentials_required", MsgCredentials)
	}
	return dev, c.client(dev.Address, dev.Creds), nil
}

// Status is the answer of the command status.
func (c *Core) Status(ctx context.Context, authorized bool) map[string]any {
	conf := c.Store.Get()
	c.mu.Lock()
	dev, need, choose, found, sv := c.device, c.needCreds, c.choose, c.found, c.serverVersion
	c.mu.Unlock()
	out := map[string]any{"version": c.Opt.Version, "os": c.OS, "arch": runtime.GOARCH, "paired": conf.Key != "", "authorized": authorized,
		"credentials_required": need, "choice_required": choose, "server_version": sv}
	if !authorized {
		return out
	}
	out["agent_id"], out["host"], out["site"] = conf.AgentID, c.Host, conf.Site
	out["pending_events"] = c.J.PendingCount()
	out["found"] = found
	if dev != nil {
		info := map[string]any{"address": dev.Address, "model": dev.Model, "serial": dev.Serial, "fiscal_number": dev.FiscalNumber}
		if !need {
			cctx, cancel := context.WithTimeout(ctx, 5*time.Second)
			st, err := c.client(dev.Address, dev.Creds).GetState(cctx)
			cancel()
			if err == nil {
				info["state"], info["printable"] = st, st.Printable()
				if errs := st.Errors(); len(errs) > 0 {
					info["message"] = mg.Message(errs)
				}
			} else {
				info["error"] = err.Error()
			}
		}
		out["device"] = info
	}
	return out
}

// ---------------------------------------------------------------- fiscal operations

// Task is the client task of the server (ROZ-307 ClientTask + the fields of prepare).
type Task map[string]any

func (t Task) str(key string) string {
	if v, ok := t[key].(string); ok {
		return v
	}
	return ""
}

// operations: the FiscalDevice operations of the MG provider and their device calls.
var operations = map[string]struct {
	method string
	paths  []string
	kind   string
}{
	"status":      {http.MethodGet, []string{"/cgi/state"}, ""},
	"open_shift":  {http.MethodGet, []string{"/cgi/state"}, ""},
	"sell":        {http.MethodPost, []string{"/cgi/chk"}, "F"},
	"refund":      {http.MethodPost, []string{"/cgi/chk"}, "R"},
	"service_in":  {http.MethodPost, []string{"/cgi/chk"}, "IO"},
	"service_out": {http.MethodPost, []string{"/cgi/chk"}, "IO"},
	"copy":        {http.MethodPost, []string{"/cgi/chk"}, "L"},
	"x_report":    {http.MethodGet, []string{"/cgi/proc/printreport?1", "/cgi/proc/printreport?10"}, ""},
	"close_shift": {http.MethodGet, []string{"/cgi/proc/printreport?0"}, ""},
}

// Operations lists the fiscal operations.
func Operations() []string {
	var out []string
	for k := range operations {
		out = append(out, k)
	}
	return out
}

func (c *Core) saveFiscal() { store.WriteFile(c.fiscPath, c.fisc) }

func (c *Core) cachedAnswer(taskID string) map[string]any {
	for _, r := range c.fisc.Results {
		if r.TaskID == taskID {
			return r.Answer
		}
	}
	return nil
}

func (c *Core) remember(taskID string, answer map[string]any) {
	c.fisc.Results = append(c.fisc.Results, cached{TaskID: taskID, Answer: answer})
	if len(c.fisc.Results) > 100 {
		c.fisc.Results = c.fisc.Results[len(c.fisc.Results)-100:]
	}
}

// firstComment is the comment C with the number of the HiveFirm document (the first C row).
func firstComment(body map[string]any, kind string) string {
	rows, _ := body[kind].([]any)
	for _, r := range rows {
		if row, ok := r.(map[string]any); ok {
			if cm, ok := row["C"].(map[string]any); ok {
				s, _ := cm["cm"].(string)
				return s
			}
		}
	}
	return ""
}

// tapeMatch finds the last receipt of the tape and tells whether it carries the comment.
func tapeMatch(tape []map[string]any, comment string) map[string]any {
	for i := len(tape) - 1; i >= 0; i-- {
		obj := tape[i]
		for _, kind := range []string{"F", "R", "IO"} {
			rows, ok := obj[kind].([]any)
			if !ok {
				continue
			}
			for _, r := range rows {
				if row, ok := r.(map[string]any); ok {
					if cm, ok := row["C"].(map[string]any); ok && cm["cm"] == comment {
						return obj
					}
				}
			}
			return nil // the last receipt is another one
		}
	}
	return nil
}

// Tables reads the tables Tax and Pay of the device for prepare.
func (c *Core) Tables(ctx context.Context) (map[string]any, error) {
	dev, cl, err := c.current(ctx)
	if err != nil {
		return nil, err
	}
	tax, err := cl.Table(ctx, "Tax")
	if err != nil {
		return nil, c.deviceFailure(err)
	}
	pay, err := cl.Table(ctx, "Pay")
	if err != nil {
		return nil, c.deviceFailure(err)
	}
	return map[string]any{"Tax": tax, "Pay": pay, "fiscal_number": dev.FiscalNumber, "serial": dev.Serial}, nil
}

func (c *Core) deviceFailure(err error) error {
	var de *mg.DeviceError
	if errors.As(err, &de) {
		return &Error{Status: http.StatusConflict, Code: "device_error", Message: mg.Message(de.Codes), Extra: map[string]any{"codes": de.Codes}}
	}
	if errors.Is(err, mg.ErrUnauthorized) {
		c.mu.Lock()
		c.needCreds = true
		c.mu.Unlock()
		return fail(http.StatusUnauthorized, "credentials_required", MsgCredentials)
	}
	c.mu.Lock()
	c.device = nil
	c.mu.Unlock()
	return fail(http.StatusGatewayTimeout, "connection_lost", MsgLost)
}

// Fiscal executes a client task of the server on the device and returns the envelope of accept:
// {task_id, checksum, http_status, fiscal_number, Tax, Pay, body}, plus ok, message, pending, no.
func (c *Core) Fiscal(ctx context.Context, op string, task Task) (map[string]any, error) {
	spec, ok := operations[op]
	if !ok {
		return nil, fail(http.StatusNotFound, "operation", MsgBadTask)
	}
	if t := task.str("operation"); t != "" && t != op {
		return nil, fail(http.StatusBadRequest, "task", MsgBadTask)
	}
	method, path := task.str("method"), task.str("path")
	if method == "" {
		method = spec.method
	}
	if path == "" {
		path = spec.paths[0]
	}
	valid := method == spec.method
	pathOK := false
	for _, p := range spec.paths {
		pathOK = pathOK || p == path
	}
	body, _ := task["body"].(map[string]any)
	if spec.kind != "" {
		_, has := body[spec.kind]
		valid = valid && has && len(body) == 1
	}
	if !valid || !pathOK {
		return nil, fail(http.StatusBadRequest, "task", MsgBadTask)
	}
	taskID := task.str("task_id")
	dev, cl, err := c.current(ctx)
	if err != nil {
		return nil, err
	}
	if serial := task.str("serial_number"); serial != "" && serial != dev.Serial {
		return nil, fail(http.StatusConflict, "device", MsgOtherDevice)
	}
	c.fiscal.Lock()
	defer c.fiscal.Unlock()
	if taskID != "" {
		if answer := c.cachedAnswer(taskID); answer != nil {
			return answer, nil
		}
	}
	envelope := map[string]any{"task_id": taskID, "checksum": task["checksum"], "fiscal_number": dev.FiscalNumber, "operation": op}
	c.Broadcast(map[string]any{"type": "progress", "operation": op, "task_id": taskID, "stage": "start"})
	defer c.Broadcast(map[string]any{"type": "progress", "operation": op, "task_id": taskID, "stage": "end"})
	start := time.Now()
	switch op {
	case "status", "open_shift":
		st, err := cl.GetState(ctx)
		if err != nil {
			return nil, c.deviceFailure(err)
		}
		envelope["http_status"], envelope["body"] = 200, st
		envelope["ok"] = st.Printable()
		if op == "open_shift" {
			if !st.Printable() {
				envelope["message"] = MsgPrintBlocked
				if errs := st.Errors(); len(errs) > 0 {
					envelope["message"] = mg.Message(errs)
				}
			} else if drift := time.Since(st.Time()); drift > time.Minute || drift < -time.Minute {
				if err := cl.SetClock(ctx, time.Now()); err != nil {
					return nil, c.deviceFailure(err)
				}
				envelope["clock_set"] = true
				c.J.Info("agent.setclock", "Час апарата синхронізовано", map[string]any{"drift_s": int(drift.Seconds())})
			}
		}
		return envelope, nil
	case "x_report", "close_shift":
		status, data, err := cl.Do(ctx, method, path, nil)
		if err != nil {
			return nil, c.deviceFailure(err)
		}
		if status == http.StatusUnauthorized {
			return nil, c.deviceFailure(mg.ErrUnauthorized)
		}
		return c.finish(ctx, cl, op, taskID, envelope, status, data, start), nil
	}
	// receipts: sell, refund, service_in, service_out, copy
	tax, err := cl.Table(ctx, "Tax")
	if err != nil {
		return nil, c.deviceFailure(err)
	}
	pay, err := cl.Table(ctx, "Pay")
	if err != nil {
		return nil, c.deviceFailure(err)
	}
	envelope["Tax"], envelope["Pay"] = tax, pay
	comment := firstComment(body, spec.kind)
	if _, sent := c.fisc.Inflight[taskID]; sent && taskID != "" && comment != "" {
		// Repeat after a lost answer: the receipt may be printed already — check the last receipt.
		tape, err := cl.Tape(ctx)
		if err != nil {
			return nil, c.deviceFailure(err)
		}
		if obj := tapeMatch(tape, comment); obj != nil {
			delete(c.fisc.Inflight, taskID)
			envelope["http_status"], envelope["body"], envelope["recovered"] = 200, obj, true
			c.J.Info("agent.duplicate_check", "Чек уже пробито, повтор не відправлено", map[string]any{"task_id": taskID, "no": obj["no"], "comment": comment})
			answer := c.complete(op, taskID, envelope, obj)
			c.saveFiscal()
			return answer, nil
		}
		c.J.Info("agent.duplicate_check", "Останній чек апарата інший: чек відправляється", map[string]any{"task_id": taskID, "comment": comment})
	}
	payload, _ := json.Marshal(body)
	if taskID != "" && comment != "" {
		c.fisc.Inflight[taskID] = comment
		c.saveFiscal()
	}
	status, data, err := cl.Do(ctx, http.MethodPost, "/cgi/chk", payload)
	if err != nil {
		c.J.Error("agent.fiscal", MsgLost, map[string]any{"operation": op, "task_id": taskID, "error": err.Error()})
		c.mu.Lock()
		c.device = nil // search again before the next command
		c.mu.Unlock()
		return nil, fail(http.StatusGatewayTimeout, "connection_lost", MsgLost)
	}
	if status == http.StatusUnauthorized {
		delete(c.fisc.Inflight, taskID)
		c.saveFiscal()
		return nil, c.deviceFailure(mg.ErrUnauthorized)
	}
	delete(c.fisc.Inflight, taskID)
	answer := c.finish(ctx, cl, op, taskID, envelope, status, data, start)
	c.saveFiscal()
	return answer, nil
}

// finish turns the answer of the device into the envelope and journals it.
func (c *Core) finish(ctx context.Context, cl *mg.Client, op, taskID string, envelope map[string]any, status int, data []byte, start time.Time) map[string]any {
	var obj map[string]any
	json.Unmarshal(data, &obj)
	if obj == nil {
		obj = map[string]any{}
	}
	envelope["http_status"], envelope["body"] = status, obj
	if de := mg.DeviceErr(data); de != nil || status != http.StatusOK {
		codes := []string{fmt.Sprintf("HTTP %d", status)}
		if de != nil {
			codes = de.Codes
		}
		envelope["ok"], envelope["error"], envelope["codes"], envelope["message"] = false, "device_error", codes, mg.Message(codes)
		c.J.Add("error", "agent.fiscal_error", mg.Message(codes), map[string]any{"operation": op, "task_id": taskID, "codes": codes, "body": obj}, time.Since(start))
		return envelope
	}
	if op == "close_shift" || op == "x_report" {
		if st, err := cl.GetState(ctx); err == nil {
			envelope["z"] = st.CurrZ()
		}
	}
	return c.complete(op, taskID, envelope, obj)
}

func (c *Core) complete(op, taskID string, envelope, obj map[string]any) map[string]any {
	envelope["ok"] = true
	data := map[string]any{"operation": op, "task_id": taskID}
	for _, k := range []string{"no", "DI", "datetime"} {
		if v, ok := obj[k]; ok {
			envelope[k], data[k] = v, v
		}
	}
	pending := obj["pending"] == float64(1) || obj["Pending"] == float64(1)
	if pending {
		envelope["pending"], envelope["message"] = 1, mg.MsgPending
		data["pending"] = 1
	}
	if z, ok := envelope["z"]; ok {
		data["z"] = z
	}
	if r, ok := envelope["recovered"]; ok {
		data["recovered"] = r
	}
	level, message := "info", "Операцію апарата виконано"
	if pending {
		level, message = "warning", mg.MsgPending
	}
	c.J.Add(level, "agent.fiscal", message, data, 0)
	if taskID != "" {
		c.remember(taskID, envelope)
	}
	return envelope
}

// Drawer opens the cash drawer through the procedure of the device.
func (c *Core) Drawer(ctx context.Context) error {
	_, cl, err := c.current(ctx)
	if err != nil {
		return err
	}
	procs, err := cl.Procedures(ctx)
	if err != nil {
		return c.deviceFailure(err)
	}
	name := mg.DrawerProcedure(procs)
	if name == "" {
		c.J.Warn("agent.drawer", MsgNoDrawer, map[string]any{"procedures": procs})
		return fail(http.StatusNotImplemented, "drawer", MsgNoDrawer)
	}
	if err := cl.JSON(ctx, http.MethodGet, "/cgi/proc/"+name, nil, nil); err != nil {
		return c.deviceFailure(err)
	}
	c.J.Info("agent.drawer", "Грошову скриньку відкрито", map[string]any{"procedure": name})
	return nil
}

// Diagnostics sends the diagnostic package to the server as one event.
func (c *Core) Diagnostics(ctx context.Context) map[string]any {
	conf := c.Store.Get()
	var adapters []map[string]any
	ifaces, _ := net.Interfaces()
	for _, ifc := range ifaces {
		addrs, _ := ifc.Addrs()
		var list []string
		for _, a := range addrs {
			list = append(list, a.String())
		}
		adapters = append(adapters, map[string]any{"name": ifc.Name, "flags": ifc.Flags.String(), "addresses": list})
	}
	c.mu.Lock()
	search := c.lastSearch
	c.mu.Unlock()
	tail := c.J.Tail(500)
	pkg := map[string]any{"version": c.Opt.Version, "os": runtime.GOOS, "arch": runtime.GOARCH, "go": runtime.Version(), "host": c.Host,
		"agent_id": conf.AgentID, "device": map[string]any{"address": conf.Device.Address, "serial": conf.Device.Serial, "model": conf.Device.Model,
			"operator": conf.Device.Operator}, "adapters": adapters, "search": search, "pending_events": c.J.PendingCount()}
	// The server keeps up to 64 KB of data: the oldest lines go first.
	for {
		pkg["journal"] = tail
		data, _ := json.Marshal(journal.MaskValue(pkg))
		if len(data) < 60000 || len(tail) == 0 {
			break
		}
		tail = tail[len(tail)/4+1:]
	}
	c.J.Info("agent.diagnostics", "Пакет діагностики", pkg)
	delivered := c.Flush(ctx)
	return map[string]any{"lines": len(tail), "delivered": delivered}
}
