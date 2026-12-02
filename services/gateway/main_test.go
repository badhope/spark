package main

import (
	"bufio"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
)

func quiet() *slog.Logger {
	return slog.New(slog.NewTextHandler(io.Discard, nil))
}

func TestAuthRejectsMissingAndAcceptsHeader(t *testing.T) {
	next := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) })
	h := auth("sekret", next)

	req := httptest.NewRequest(http.MethodGet, "/api/config", nil) // RemoteAddr 192.0.2.1
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusUnauthorized {
		t.Fatalf("want 401, got %d", rec.Code)
	}

	req = httptest.NewRequest(http.MethodGet, "/api/config", nil)
	req.Header.Set("X-Spark-Token", "sekret")
	rec = httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != 200 {
		t.Fatalf("want 200, got %d", rec.Code)
	}

	req = httptest.NewRequest(http.MethodGet, "/api/config", nil)
	req.Header.Set("Authorization", "Bearer sekret")
	rec = httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != 200 {
		t.Fatalf("want 200 via bearer, got %d", rec.Code)
	}
}

func TestLoopbackSkipsToken(t *testing.T) {
	next := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) })
	req := httptest.NewRequest(http.MethodGet, "/api/config", nil)
	req.RemoteAddr = "127.0.0.1:5555"
	rec := httptest.NewRecorder()
	auth("sekret", next).ServeHTTP(rec, req)
	if rec.Code != 200 {
		t.Fatalf("loopback must bypass token, got %d", rec.Code)
	}
}

func TestRateLimitIsPerIP(t *testing.T) {
	next := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) })
	h := newIPLimiter(1, 1).wrap(next)

	req := httptest.NewRequest(http.MethodGet, "/api/chat/stream", nil)
	req.RemoteAddr = "203.0.113.7:1111"
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != 200 {
		t.Fatalf("first request should pass, got %d", rec.Code)
	}

	req = httptest.NewRequest(http.MethodGet, "/api/chat/stream", nil)
	req.RemoteAddr = "203.0.113.7:1111"
	rec = httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusTooManyRequests {
		t.Fatalf("second request should be limited, got %d", rec.Code)
	}

	req = httptest.NewRequest(http.MethodGet, "/api/chat/stream", nil)
	req.RemoteAddr = "203.0.113.8:1111"
	rec = httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != 200 {
		t.Fatalf("other IP must have its own bucket, got %d", rec.Code)
	}
}

// The whole point of FlushInterval=-1: the first SSE frame must reach the
// client long before the turn ends, otherwise phones see a blank screen.
func TestSSEStreamsIncrementally(t *testing.T) {
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		flusher, _ := w.(http.Flusher)
		for i, chunk := range []string{"a", "b", "c"} {
			_, _ = w.Write([]byte("data:" + chunk + "\n\n"))
			if flusher != nil {
				flusher.Flush()
			}
			if i < 2 {
				time.Sleep(70 * time.Millisecond)
			}
		}
	}))
	defer upstream.Close()

	u, _ := url.Parse(upstream.URL)
	srv := httptest.NewServer(newRouter(config{token: "sekret", rps: 1000, burst: 1000}, u, quiet()))
	defer srv.Close()

	req, _ := http.NewRequest(http.MethodGet, srv.URL+"/api/chat/stream", nil)
	req.Header.Set("X-Spark-Token", "sekret")
	start := time.Now()
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()

	br := bufio.NewReader(resp.Body)
	line, err := br.ReadString('\n')
	if err != nil {
		t.Fatal(err)
	}
	if elapsed := time.Since(start); elapsed > 60*time.Millisecond {
		t.Fatalf("first frame took %v, proxy is buffering", elapsed)
	}
	if !strings.HasPrefix(line, "data:a") {
		t.Fatalf("unexpected first frame %q", line)
	}
}

func TestHealthz(t *testing.T) {
	u, _ := url.Parse("http://127.0.0.1:1")
	srv := httptest.NewServer(newRouter(config{token: "sekret"}, u, quiet()))
	defer srv.Close()

	req, _ := http.NewRequest(http.MethodGet, srv.URL+"/healthz", nil)
	req.Header.Set("X-Spark-Token", "sekret")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		t.Fatalf("healthz got %d", resp.StatusCode)
	}
}
