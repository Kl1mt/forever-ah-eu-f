// Package limits bounds the connections and the requests that Caddy serves at once (spec 10
// section 8). Caddy has no such setting of its own.
//
//   - conn_limit, a listener wrapper: open connections, counted before TLS;
//   - active_limit, a handler: requests that run at once.
//
// Both take `per_address` and `total`; one that is left out or 0 does not count.
package limits

import (
	"errors"
	"net"
	"net/http"
	"net/netip"
	"strconv"
	"sync"

	"github.com/caddyserver/caddy/v2"
	"github.com/caddyserver/caddy/v2/caddyconfig/caddyfile"
	"github.com/caddyserver/caddy/v2/caddyconfig/httpcaddyfile"
	"github.com/caddyserver/caddy/v2/modules/caddyhttp"
)

func init() {
	caddy.RegisterModule(&ConnLimit{})
	caddy.RegisterModule(&ActiveLimit{})
	httpcaddyfile.RegisterHandlerDirective("active_limit", func(h httpcaddyfile.Helper) (caddyhttp.MiddlewareHandler, error) {
		m := new(ActiveLimit)
		return m, m.UnmarshalCaddyfile(h.Dispenser)
	})
	// After the headers, which a refusal carries too, and before all that holds memory.
	httpcaddyfile.RegisterDirectiveOrder("active_limit", httpcaddyfile.After, "header")
}

// Limits is how many one address and all together may hold at once.
type Limits struct {
	PerAddress int `json:"per_address,omitempty"`
	Total      int `json:"total,omitempty"`
}

// UnmarshalCaddyfile reads `name { per_address N; total N }`.
func (l *Limits) UnmarshalCaddyfile(d *caddyfile.Dispenser) error {
	d.Next()
	if d.NextArg() {
		return d.ArgErr()
	}
	for d.NextBlock(0) {
		name := d.Val()
		if !d.NextArg() {
			return d.ArgErr()
		}
		value, err := strconv.Atoi(d.Val())
		if err != nil || value < 1 {
			return d.Errf("%s must be a number above 0, not %q", name, d.Val())
		}
		switch name {
		case "per_address":
			l.PerAddress = value
		case "total":
			l.Total = value
		default:
			return d.Errf("unknown option %s", name)
		}
		if d.NextArg() {
			return d.ArgErr()
		}
	}
	return nil
}

// counter counts what is held now, by address and in all.
type counter struct {
	mu    sync.Mutex
	all   int
	byKey map[netip.Prefix]int
}

func (c *counter) take(l Limits, key netip.Prefix) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	if l.Total > 0 && c.all >= l.Total || l.PerAddress > 0 && c.byKey[key] >= l.PerAddress {
		return false
	}
	c.all++
	c.byKey[key]++
	return true
}

func (c *counter) give(key netip.Prefix) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.all--
	if c.byKey[key]--; c.byKey[key] == 0 {
		delete(c.byKey, key)
	}
}

// One counter for all listeners and servers: they share the memory.
var (
	conns  = counter{byKey: map[netip.Prefix]int{}}
	active = counter{byKey: map[netip.Prefix]int{}}
)

// key is the client: its IPv4 address, or the /64 of an IPv6 one, which a single line has
// for itself. free is true for the container itself (the health check).
func key(address string) (k netip.Prefix, free bool) {
	if host, _, err := net.SplitHostPort(address); err == nil {
		address = host
	}
	ip, err := netip.ParseAddr(address)
	if err != nil {
		return netip.Prefix{}, false // all unknown ones together
	}
	ip = ip.Unmap().WithZone("")
	bits := 32
	if ip.Is6() {
		bits = 64
	}
	k, _ = ip.Prefix(bits)
	return k, ip.IsLoopback()
}

// ConnLimit closes a new connection at once when too many are open.
type ConnLimit struct{ Limits }

func (*ConnLimit) CaddyModule() caddy.ModuleInfo {
	return caddy.ModuleInfo{ID: "caddy.listeners.conn_limit", New: func() caddy.Module { return new(ConnLimit) }}
}

func (m *ConnLimit) WrapListener(ln net.Listener) net.Listener {
	return &listener{Listener: ln, limits: m.Limits}
}

type listener struct {
	net.Listener
	limits Limits
}

func (l *listener) Accept() (net.Conn, error) {
	for {
		c, err := l.Listener.Accept()
		if err != nil {
			return nil, err
		}
		k, free := key(c.RemoteAddr().String())
		if free {
			return c, nil
		}
		if conns.take(l.limits, k) {
			return &conn{Conn: c, key: k}, nil
		}
		if t, ok := c.(interface{ SetLinger(int) error }); ok {
			_ = t.SetLinger(0) // a reset: nothing of it stays behind in the kernel either
		}
		_ = c.Close()
	}
}

type conn struct {
	net.Conn
	key  netip.Prefix
	once sync.Once
}

func (c *conn) Close() error {
	err := c.Conn.Close()
	c.once.Do(func() { conns.give(c.key) })
	return err
}

// ActiveLimit answers 429 at once when too many requests run.
type ActiveLimit struct{ Limits }

func (*ActiveLimit) CaddyModule() caddy.ModuleInfo {
	return caddy.ModuleInfo{ID: "http.handlers.active_limit", New: func() caddy.Module { return new(ActiveLimit) }}
}

func (m *ActiveLimit) ServeHTTP(w http.ResponseWriter, r *http.Request, next caddyhttp.Handler) error {
	address, _ := caddyhttp.GetVar(r.Context(), caddyhttp.ClientIPVarKey).(string)
	k, free := key(address)
	if free {
		return next.ServeHTTP(w, r)
	}
	if !active.take(m.Limits, k) {
		w.Header().Set("Retry-After", "5")
		return caddyhttp.Error(http.StatusTooManyRequests, errors.New("too many requests at once"))
	}
	defer active.give(k)
	err := next.ServeHTTP(w, r)
	if err == nil && r.ProtoMajor == 2 {
		// Go sends the rest of an answer after the handlers are done. A request counts until
		// its answer is sent, so send it here.
		_ = http.NewResponseController(w).Flush()
	}
	return err
}

var (
	_ caddy.ListenerWrapper       = (*ConnLimit)(nil)
	_ caddyfile.Unmarshaler       = (*ConnLimit)(nil)
	_ caddyhttp.MiddlewareHandler = (*ActiveLimit)(nil)
	_ caddyfile.Unmarshaler       = (*ActiveLimit)(nil)
)
