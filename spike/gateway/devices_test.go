package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func tokenDigest(token string) string {
	sum := sha256.Sum256([]byte(token))
	return hex.EncodeToString(sum[:])
}

func writeDevices(t *testing.T, path string, items []map[string]any) {
	t.Helper()
	raw, err := json.Marshal(map[string]any{"devices": items})
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, raw, 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestDeviceTokenVerifierAcceptsLiveDigest(t *testing.T) {
	path := filepath.Join(t.TempDir(), "devices.json")
	writeDevices(t, path, []map[string]any{{
		"id":         "dev_test",
		"token_hash": tokenDigest("phone-token"),
		"expires_at": float64(time.Now().Add(time.Hour).Unix()),
	}})
	v := newDeviceTokenVerifier(path, quiet())
	if !v.Valid("phone-token") {
		t.Fatal("live device token must pass")
	}
	if v.Valid("wrong-token") {
		t.Fatal("wrong token must fail")
	}
}

func TestDeviceTokenVerifierRejectsExpired(t *testing.T) {
	path := filepath.Join(t.TempDir(), "devices.json")
	writeDevices(t, path, []map[string]any{{
		"id":         "dev_expired",
		"token_hash": tokenDigest("old-token"),
		"expires_at": float64(time.Now().Add(-time.Minute).Unix()),
	}})
	v := newDeviceTokenVerifier(path, quiet())
	if v.Valid("old-token") {
		t.Fatal("expired device token must fail")
	}
}

func TestDeviceFileRevocationPropagates(t *testing.T) {
	path := filepath.Join(t.TempDir(), "devices.json")
	writeDevices(t, path, []map[string]any{{
		"id":         "dev_test",
		"token_hash": tokenDigest("phone-token"),
		"expires_at": float64(time.Now().Add(time.Hour).Unix()),
	}})
	v := newDeviceTokenVerifier(path, quiet())
	if !v.Valid("phone-token") {
		t.Fatal("token should start valid")
	}
	// The verifier throttles file checks to once a second; wait past the window.
	time.Sleep(1100 * time.Millisecond)
	writeDevices(t, path, []map[string]any{})
	if v.Valid("phone-token") {
		t.Fatal("revoked token must fail after reload")
	}
}

func TestRouterAcceptsPairedDeviceToken(t *testing.T) {
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
	}))
	defer upstream.Close()
	u, _ := url.Parse(upstream.URL)

	path := filepath.Join(t.TempDir(), "devices.json")
	writeDevices(t, path, []map[string]any{{
		"id":         "dev_router",
		"token_hash": tokenDigest("router-phone"),
		"expires_at": float64(time.Now().Add(time.Hour).Unix()),
	}})
	cfg := config{devicesPath: path, requireToken: true, rps: 1000, burst: 1000}
	srv := httptest.NewServer(newRouter(cfg, u, quiet()))
	defer srv.Close()

	req, _ := http.NewRequest(http.MethodGet, srv.URL+"/api/config", nil)
	req.Header.Set("X-Spark-Token", "router-phone")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("paired device token should pass, got %d", resp.StatusCode)
	}

	req, _ = http.NewRequest(http.MethodGet, srv.URL+"/api/config", nil)
	req.Header.Set("X-Spark-Token", "not-paired")
	resp, err = http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusUnauthorized {
		t.Fatalf("unknown token should be 401, got %d", resp.StatusCode)
	}
}

func TestPairClaimIsUnauthenticated(t *testing.T) {
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
	}))
	defer upstream.Close()
	u, _ := url.Parse(upstream.URL)
	cfg := config{requireToken: true, rps: 1000, burst: 1000}
	srv := httptest.NewServer(newRouter(cfg, u, quiet()))
	defer srv.Close()

	resp, err := http.Post(srv.URL+"/api/pair/claim", "application/json", nil)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("pair claim without token should be allowed, got %d", resp.StatusCode)
	}
}

func TestStaticAssetsDoNotRequireToken(t *testing.T) {
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprint(w, "upstream")
	}))
	defer upstream.Close()
	u, _ := url.Parse(upstream.URL)

	dir := t.TempDir()
	if err := os.MkdirAll(filepath.Join(dir, "assets"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "index.html"), []byte("<html>spark</html>"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "assets", "app.js"), []byte("console.log(1)"), 0o644); err != nil {
		t.Fatal(err)
	}

	cfg := config{staticDir: dir, rps: 1000, burst: 1000}
	srv := httptest.NewServer(newRouter(cfg, u, quiet()))
	defer srv.Close()

	resp, err := http.Get(srv.URL + "/assets/app.js")
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("asset without token should be 200, got %d", resp.StatusCode)
	}
	if got := resp.Header.Get("Cache-Control"); got != "public, max-age=31536000, immutable" {
		t.Fatalf("unexpected cache header %q", got)
	}

	resp, err = http.Get(srv.URL + "/")
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("index without token should be 200, got %d", resp.StatusCode)
	}
}

func TestReadyzFollowsUpstream(t *testing.T) {
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
	}))
	defer upstream.Close()
	u, _ := url.Parse(upstream.URL)
	srv := httptest.NewServer(newRouter(config{rps: 1000, burst: 1000}, u, quiet()))
	defer srv.Close()

	resp, err := http.Get(srv.URL + "/readyz")
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("readyz should be 200, got %d", resp.StatusCode)
	}

	down, _ := url.Parse("http://127.0.0.1:1")
	bad := httptest.NewServer(newRouter(config{rps: 1000, burst: 1000}, down, quiet()))
	defer bad.Close()
	resp, err = http.Get(bad.URL + "/readyz")
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusServiceUnavailable {
		t.Fatalf("unreachable upstream should be 503, got %d", resp.StatusCode)
	}
}
