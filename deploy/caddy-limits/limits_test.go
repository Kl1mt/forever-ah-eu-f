package limits

import (
	"context"
	"crypto/tls"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"testing"
	"time"

	"github.com/caddyserver/caddy/v2/caddyconfig/caddyfile"
	"github.com/caddyserver/caddy/v2/modules/caddyhttp"
	"golang.org/x/net/http2"
)

func TestKey(t *testing.T) {
	for address, want := range map[string]string{
		"203.0.113.7:5000":          "203.0.113.7/32",
		"203.0.113.7":               "203.0.113.7/32",
		"[::ffff:203.0.113.7]:5000": "203.0.113.7/32",
		"[2001:db8:1:2:3::4]:5000":  "2001:db8:1:2::/64",
		"2001:db8:1:2:9::9":         "2001:db8:1:2::/64",
	} {
		if got, free := key(address); got.String() != want || free {
			t.Errorf("key(%s) = %s, %t; want %s", address, got, free, want)
		}
	}
	for _, own := range []string{"127.0.0.1:5000", "[::1]:5000"} {
		if _, free := key(own); !free {
			t.Errorf("%s must not be counted", own)
		}
	}
}

func TestCounter(t *testing.T) {
	c := counter{byKey: map[netip.Prefix]int{}}
	a, _ := key("203.0.113.1")
	b, _ := key("203.0.113.2")
	l := Limits{PerAddress: 2, Total: 3}
	if !c.take(l, a) || !c.take(l, a) || c.take(l, a) {
		t.Fatal("an address gets two")
	}
	if !c.take(l, b) || c.take(l, b) {
		t.Fatal("all together get three")
	}
	c.give(a)
	if !c.take(l, b) {
		t.Fatal("a place that was given back is free")
	}
	c.give(a)
	c.give(b)
	c.give(b)
	if c.all != 0 || len(c.byKey) != 0 {
		t.Fatalf("something stays behind: %+v", c.byKey)
	}
	if !c.take(Limits{}, a) {
		t.Fatal("0 does not limit")
	}
}

// far makes a connection look as if it came from another address: 127.0.0.1 is not counted.
type far struct{ net.Listener }
type farConn struct{ net.Conn }

func (f far) Accept() (net.Conn, error) {
	c, err := f.Listener.Accept()
	if err != nil {
		return nil, err
	}
	return farConn{c}, nil
}
func (farConn) RemoteAddr() net.Addr { return &net.TCPAddr{IP: net.IPv4(203, 0, 113, 9), Port: 1} }

func TestListener(t *testing.T) {
	inner, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer inner.Close()
	ln := (&ConnLimit{Limits{PerAddress: 1}}).WrapListener(far{inner})
	got := make(chan net.Conn)
	go func() {
		for {
			c, err := ln.Accept()
			if err != nil {
				return
			}
			got <- c
		}
	}()
	dial := func() net.Conn {
		c, err := net.Dial("tcp", inner.Addr().String())
		if err != nil {
			t.Fatal(err)
		}
		return c
	}
	defer dial().Close()
	first := <-got
	second := dial()
	defer second.Close()
	if _, err := second.Read(make([]byte, 1)); err == nil {
		t.Fatal("the second one must be closed")
	}
	first.Close()
	first.Close() // counts once
	defer dial().Close()
	(<-got).Close()
	if conns.all != 0 {
		t.Fatalf("%d connections are still counted", conns.all)
	}
}

func TestCaddyfile(t *testing.T) {
	var l Limits
	if err := l.UnmarshalCaddyfile(caddyfile.NewTestDispenser("x {\n per_address 5\n total 9\n}")); err != nil || l != (Limits{5, 9}) {
		t.Fatal(l, err)
	}
	for _, bad := range []string{"x 5", "x {\n total\n}", "x {\n total 0\n}", "x {\n total 5 6\n}", "x {\n other 5\n}"} {
		if (&Limits{}).UnmarshalCaddyfile(caddyfile.NewTestDispenser(bad)) == nil {
			t.Errorf("%q must be refused", bad)
		}
	}
}

// A request counts until its answer is sent, not only until the handlers are done.
func TestActiveLimitCountsUntilTheAnswerIsSent(t *testing.T) {
	limit := &ActiveLimit{Limits{PerAddress: 1}}
	small := caddyhttp.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) error {
		_, err := w.Write([]byte("{}"))
		return err
	})
	codes := make(chan int, 2)
	srv := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		vars := map[string]any{caddyhttp.ClientIPVarKey: "203.0.113.9"}
		err := limit.ServeHTTP(w, r.WithContext(context.WithValue(r.Context(), caddyhttp.VarsCtxKey, vars)), small)
		if err != nil {
			codes <- err.(caddyhttp.HandlerError).StatusCode
			return
		}
		codes <- http.StatusOK
	}))
	srv.EnableHTTP2 = true
	srv.StartTLS()
	defer srv.Close()
	raw, err := tlsDial(srv)
	if err != nil {
		t.Fatal(err)
	}
	defer raw.Close()
	f := http2.NewFramer(raw, raw)
	_, _ = io.WriteString(raw, http2.ClientPreface)
	_ = f.WriteSettings(http2.Setting{ID: http2.SettingInitialWindowSize, Val: 0})
	for _, stream := range []uint32{1, 3} {
		// GET / over https, from the static table of HPACK, and the authority "a".
		_ = f.WriteHeaders(http2.HeadersFrameParam{
			StreamID: stream, EndStream: true, EndHeaders: true,
			BlockFragment: []byte{0x82, 0x84, 0x87, 0x01, 0x01, 'a'},
		})
	}
	select {
	case code := <-codes:
		if code != http.StatusTooManyRequests {
			t.Fatalf("the second request was done with %d", code)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("the second request was not refused")
	}
	_ = f.WriteWindowUpdate(1, 10)
	_ = f.WriteWindowUpdate(3, 10)
	select {
	case code := <-codes:
		if code != http.StatusOK {
			t.Fatalf("the first request ended with %d", code)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("the first request did not end when its answer was read")
	}
}

func tlsDial(srv *httptest.Server) (net.Conn, error) {
	return tls.Dial("tcp", srv.Listener.Addr().String(), &tls.Config{InsecureSkipVerify: true, NextProtos: []string{"h2"}})
}
