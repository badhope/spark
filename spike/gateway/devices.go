package main

// Device-token verification for the Go edge.
//
// Python remains the authority that mints, revokes and audits device tokens;
// this file only reads the same digest file to reject bad tokens before they
// reach the worker. A revoked token becomes invalid within one reload window.
import (
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"log/slog"
	"os"
	"sync"
	"time"
)

type deviceRecord struct {
	TokenHash string  `json:"token_hash"`
	ExpiresAt float64 `json:"expires_at"`
}

type deviceFile struct {
	Devices []deviceRecord `json:"devices"`
}

type deviceTokenVerifier struct {
	path      string
	logger    *slog.Logger
	mu        sync.RWMutex
	records   []deviceRecord
	modTime   time.Time
	size      int64
	lastCheck time.Time
}

func newDeviceTokenVerifier(path string, logger *slog.Logger) *deviceTokenVerifier {
	v := &deviceTokenVerifier{path: path, logger: logger, lastCheck: time.Now()}
	v.reload()
	return v
}

func (v *deviceTokenVerifier) maybeReload() {
	now := time.Now()
	v.mu.Lock()
	if now.Sub(v.lastCheck) < time.Second {
		v.mu.Unlock()
		return
	}
	v.lastCheck = now
	v.mu.Unlock()
	v.reload()
}

func (v *deviceTokenVerifier) reload() {
	info, err := os.Stat(v.path)
	if err != nil {
		return
	}
	v.mu.Lock()
	defer v.mu.Unlock()
	if info.ModTime().Equal(v.modTime) && info.Size() == v.size {
		return
	}
	raw, err := os.ReadFile(v.path)
	if err != nil {
		return
	}
	var parsed deviceFile
	if err := json.Unmarshal(raw, &parsed); err != nil {
		v.logger.Warn("device file malformed; keeping previous token set", "err", err)
		return
	}
	records := make([]deviceRecord, 0, len(parsed.Devices))
	for _, item := range parsed.Devices {
		if item.TokenHash != "" {
			records = append(records, item)
		}
	}
	v.records = records
	v.modTime = info.ModTime()
	v.size = info.Size()
}

// Valid hashes the supplied token and compares it in constant time with every
// unexpired digest. The file is re-read at most once per second so a revoke
// propagates quickly without adding a disk read to every proxied request.
func (v *deviceTokenVerifier) Valid(token string) bool {
	if token == "" {
		return false
	}
	v.maybeReload()
	v.mu.RLock()
	records := v.records
	v.mu.RUnlock()
	raw := sha256.Sum256([]byte(token))
	digest := hex.EncodeToString(raw[:])
	now := float64(time.Now().Unix())
	for _, item := range records {
		if item.ExpiresAt > 0 && item.ExpiresAt <= now {
			continue
		}
		if subtle.ConstantTimeCompare([]byte(item.TokenHash), []byte(digest)) == 1 {
			return true
		}
	}
	return false
}
