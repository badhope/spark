// Package main is the Phase-0 spike for Spark's Go platform shell.
//
// It owns exactly what Python is worst at: HTTP/2 connection handling, auth,
// rate limiting, request identity and long-lived SSE passthrough. Everything
// behind it is the untouched Python agent worker, reached over loopback.
//
// Deliberately stdlib-only: the point is that the shell needs no framework at
// all, not that it needs a different one.
package main

import (
	"context"
	"crypto/subtle"
	"errors"
	"flag"
	"log/slog"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

type config struct {
	addr         string
	upstream     string
	token        string
	devicesPath  string
	staticDir    string
	requireToken bool
	rps          float64
	burst        float64
}

func main() {
	cfg := config{}
	flag.StringVar(&cfg.addr, "addr", "127.0.0.1:8081", "listen address")
	flag.StringVar(&cfg.upstream, "upstream", "http://127.0.0.1:8080", "python worker base URL")
	flag.StringVar(&cfg.token, "token", os.Getenv("SPARK_GATEWAY_TOKEN"), "device token required from remote callers (empty = loopback only)")
	flag.StringVar(&cfg.devicesPath, "devices", os.Getenv("SPARK_DEVICES_FILE"), "paired-device JSON file (empty = -token only)")
	flag.StringVar(&cfg.staticDir, "static", "", "built web directory whose assets are served by this edge")
	flag.BoolVar(&cfg.requireToken, "require-token", false, "require a device token even from loopback (set true behind nginx)")
	flag.Float64Var(&cfg.rps, "rps", 200, "per-IP requests per second")
	flag.Float64Var(&cfg.burst, "burst", 400, "per-IP burst")
	flag.Parse()

	logger := slog.New(slog.NewJSONHandler(os.Stdout, nil))

	upstream, err := url.Parse(cfg.upstream)
	if err != nil {
		logger.Error("bad upstream", "err", err)
		os.Exit(1)
	}

	srv := &http.Server{
		Addr:    cfg.addr,
		Handler: newRouter(cfg, upstream, logger),
		// No WriteTimeout: SSE turns legitimately run for minutes. Idle
		// connections are bounded by ReadHeaderTimeout instead.
		ReadHeaderTimeout: 10 * time.Second,
		IdleTimeout:       120 * time.Second,
		BaseContext:       func(net.Listener) context.Context { return context.Background() },
	}

	go func() {
		logger.Info("sparkd listening", "addr", cfg.addr, "upstream", cfg.upstream)
		if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			logger.Error("listen failed", "err", err)
			os.Exit(1)
		}
	}()

	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGINT, syscall.SIGTERM)
	<-stop

	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	if err := srv.Shutdown(ctx); err != nil {
		logger.Error("shutdown", "err", err)
	}
	logger.Info("sparkd stopped")
}

func newRouter(cfg config, upstream *url.URL, logger *slog.Logger) http.Handler {
	proxy := newProxy(upstream)
	limiter := newIPLimiter(cfg.rps, cfg.burst)

	var devices *deviceTokenVerifier
	if cfg.devicesPath != "" {
		devices = newDeviceTokenVerifier(cfg.devicesPath, logger)
	}
	check := func(token string) bool {
		if cfg.token != "" && subtle.ConstantTimeCompare([]byte(token), []byte(cfg.token)) == 1 {
			return true
		}
		return devices != nil && devices.Valid(token)
	}

	// Only /api/* reaches the Python worker. Static and health endpoints are
	// handled here so a phone never needs a token just to load JavaScript.
	api := http.NewServeMux()
	api.Handle("/", proxy)
	protected := authWithCheck(check, !cfg.requireToken, api)

	var indexHTML []byte
	if cfg.staticDir != "" {
		indexHTML, _ = os.ReadFile(filepath.Join(cfg.staticDir, "index.html"))
	}
	assets := http.FileServer(http.Dir(cfg.staticDir))
	assets = cacheImmutable(assets)

	root := http.NewServeMux()
	root.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, `{"ok":true}`)
	})
	root.HandleFunc("/readyz", readyHandler(upstream))
	root.Handle("/", http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if cfg.staticDir != "" && strings.HasPrefix(r.URL.Path, "/assets/") {
			assets.ServeHTTP(w, r)
			return
		}
		if cfg.staticDir != "" && r.URL.Path == "/" && (r.Method == http.MethodGet || r.Method == http.MethodHead) && len(indexHTML) > 0 {
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
			w.Header().Set("Cache-Control", "no-cache")
			_, _ = w.Write(indexHTML)
			return
		}
		// Pairing claim is the one unauthenticated API mutation: the one-time
		// code is the credential, and the phone has no token yet.
		if r.URL.Path == "/api/pair/claim" {
			proxy.ServeHTTP(w, r)
			return
		}
		protected.ServeHTTP(w, r)
	}))

	return withRequestID(logger, limiter.wrap(root))
}

func writeJSON(w http.ResponseWriter, status int, body string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_, _ = w.Write([]byte(body))
}

func cacheImmutable(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "public, max-age=31536000, immutable")
		next.ServeHTTP(w, r)
	})
}

func readyHandler(upstream *url.URL) http.HandlerFunc {
	client := &http.Client{Timeout: 2 * time.Second}
	target := *upstream
	target.Path = "/"
	target.RawQuery = ""
	return func(w http.ResponseWriter, r *http.Request) {
		req, err := http.NewRequestWithContext(r.Context(), http.MethodGet, target.String(), nil)
		if err != nil {
			writeJSON(w, http.StatusServiceUnavailable, `{"ok":false,"upstream":"invalid"}`)
			return
		}
		resp, err := client.Do(req)
		if err != nil {
			writeJSON(w, http.StatusServiceUnavailable, `{"ok":false,"upstream":"unreachable"}`)
			return
		}
		defer resp.Body.Close()
		if resp.StatusCode >= 500 {
			writeJSON(w, http.StatusServiceUnavailable, `{"ok":false,"upstream":"failing"}`)
			return
		}
		writeJSON(w, http.StatusOK, `{"ok":true}`)
	}
}

func newProxy(upstream *url.URL) *httputil.ReverseProxy {
	p := httputil.NewSingleHostReverseProxy(upstream)
	// Negative interval means "flush every write immediately", which is what
	// SSE needs. The Python side keeps owning the event format.
	p.FlushInterval = -1
	p.ErrorHandler = func(w http.ResponseWriter, r *http.Request, err error) {
		http.Error(w, `{"error":"upstream unavailable"}`, http.StatusBadGateway)
	}
	director := p.Director
	p.Director = func(r *http.Request) {
		director(r)
		r.Header.Set("X-Forwarded-Host", r.Host)
		r.Header.Set("X-Forwarded-Proto", "https")
	}
	return p
}

// auth accepts a device token in either header we already use in production.
func auth(token string, next http.Handler) http.Handler {
	return authWithCheck(func(supplied string) bool {
		return token != "" && subtle.ConstantTimeCompare([]byte(supplied), []byte(token)) == 1
	}, true, next)
}

func authWithCheck(valid func(string) bool, bypassLoopback bool, next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		// Direct loopback callers are the local operator (desktop/TUI). Behind
		// nginx every request also arrives from loopback, so production must
		// pass -require-token and authenticate the real caller.
		if bypassLoopback {
			if host, _, err := net.SplitHostPort(r.RemoteAddr); err == nil && isLoopback(host) {
				next.ServeHTTP(w, r)
				return
			}
		}
		supplied := r.Header.Get("X-Spark-Token")
		if supplied == "" {
			supplied = strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")
		}
		if !valid(supplied) {
			http.Error(w, `{"error":"unauthorized"}`, http.StatusUnauthorized)
			return
		}
		next.ServeHTTP(w, r)
	})
}

func isLoopback(host string) bool {
	if host == "localhost" {
		return true
	}
	ip := net.ParseIP(host)
	return ip != nil && ip.IsLoopback()
}

// ipLimiter is a deliberately small token bucket: per-IP, no external store.
// Phase 2 replaces it with a Redis/NATS-backed quota shared across replicas.
type ipLimiter struct {
	mu      sync.Mutex
	buckets map[string]*bucket
	rps     float64
	burst   float64
}

type bucket struct {
	tokens float64
	last   time.Time
}

func newIPLimiter(rps, burst float64) *ipLimiter {
	if rps <= 0 {
		rps = 1
	}
	if burst < 1 {
		burst = 1
	}
	return &ipLimiter{buckets: map[string]*bucket{}, rps: rps, burst: burst}
}

func (l *ipLimiter) allow(key string) bool {
	now := time.Now()
	l.mu.Lock()
	defer l.mu.Unlock()
	b, ok := l.buckets[key]
	if !ok {
		b = &bucket{tokens: l.burst, last: now}
		l.buckets[key] = b
	}
	b.tokens += now.Sub(b.last).Seconds() * l.rps
	if b.tokens > l.burst {
		b.tokens = l.burst
	}
	b.last = now
	if b.tokens < 1 {
		return false
	}
	b.tokens--
	return true
}

func (l *ipLimiter) wrap(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		host, _, err := net.SplitHostPort(r.RemoteAddr)
		if err != nil {
			host = r.RemoteAddr
		}
		if !l.allow(host) {
			w.Header().Set("Retry-After", "1")
			http.Error(w, `{"error":"rate limited"}`, http.StatusTooManyRequests)
			return
		}
		next.ServeHTTP(w, r)
	})
}

type ctxKey struct{}

func withRequestID(logger *slog.Logger, next http.Handler) http.Handler {
	var seq atomic.Uint64
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		id := r.Header.Get("X-Request-Id")
		if id == "" {
			id = "req-" + itoa(seq.Add(1))
		}
		w.Header().Set("X-Request-Id", id)
		start := time.Now()
		next.ServeHTTP(w, r)
		logger.Info("request", "id", id, "method", r.Method, "path", r.URL.Path,
			"ms", time.Since(start).Milliseconds())
	})
}

func itoa(v uint64) string {
	if v == 0 {
		return "0"
	}
	var buf [20]byte
	i := len(buf)
	for v > 0 {
		i--
		buf[i] = byte('0' + v%10)
		v /= 10
	}
	return string(buf[i:])
}
