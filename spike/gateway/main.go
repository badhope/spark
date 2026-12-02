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
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

type config struct {
	addr     string
	upstream string
	token    string
	rps      float64
	burst    float64
}

func main() {
	cfg := config{}
	flag.StringVar(&cfg.addr, "addr", "127.0.0.1:8081", "listen address")
	flag.StringVar(&cfg.upstream, "upstream", "http://127.0.0.1:8080", "python worker base URL")
	flag.StringVar(&cfg.token, "token", os.Getenv("SPARK_GATEWAY_TOKEN"), "device token required from remote callers (empty = loopback only)")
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

	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"ok":true}`))
	})
	mux.Handle("/", proxy)

	return withRequestID(logger, limiter.wrap(auth(cfg.token, mux)))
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
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		// Loopback callers are the local operator (desktop/TUI), same rule the
		// Python guard uses: no token needed.
		if host, _, err := net.SplitHostPort(r.RemoteAddr); err == nil && isLoopback(host) {
			next.ServeHTTP(w, r)
			return
		}
		if token == "" {
			http.Error(w, `{"error":"gateway token not configured"}`, http.StatusForbidden)
			return
		}
		supplied := r.Header.Get("X-Spark-Token")
		if supplied == "" {
			supplied = strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")
		}
		if subtle.ConstantTimeCompare([]byte(supplied), []byte(token)) != 1 {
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
