package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"strings"
	"sync"
	"testing"
)

type goldenCase struct {
	Name          string   `json:"name"`
	User          string   `json:"user"`
	ExpectedTypes []string `json:"expected_types"`
}

func loadGolden(t *testing.T) []goldenCase {
	t.Helper()
	raw, err := os.ReadFile("../../tests/golden/agent_turns.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases []goldenCase
	if err := json.Unmarshal(raw, &cases); err != nil {
		t.Fatal(err)
	}
	if len(cases) != 20 {
		t.Fatalf("want 20 golden cases, got %d", len(cases))
	}
	return cases
}

func replayTypes(t *testing.T, client *http.Client, base, token string, c goldenCase) []string {
	t.Helper()
	req, _ := http.NewRequest(http.MethodPost, base+"/api/chat/stream", strings.NewReader(`{"prompt":"`+c.User+`"}`))
	req.Header.Set("X-Spark-Token", token)
	req.Header.Set("X-Golden-Case", c.Name)
	resp, err := client.Do(req)
	if err != nil {
		t.Fatalf("%s: %v", c.Name, err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		t.Fatalf("%s: status %d", c.Name, resp.StatusCode)
	}
	var got []string
	sc := bufio.NewScanner(resp.Body)
	for sc.Scan() {
		line := sc.Text()
		if !strings.HasPrefix(line, "data:") {
			continue
		}
		var event struct {
			Type string `json:"type"`
		}
		if err := json.Unmarshal([]byte(strings.TrimSpace(strings.TrimPrefix(line, "data:"))), &event); err != nil {
			t.Fatalf("%s: bad frame %q: %v", c.Name, line, err)
		}
		got = append(got, event.Type)
	}
	if err := sc.Err(); err != nil {
		t.Fatalf("%s: read: %v", c.Name, err)
	}
	return got
}

func TestGoldenTwentyTurnsThroughProxy(t *testing.T) {
	cases := loadGolden(t)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		name := r.Header.Get("X-Golden-Case")
		for _, c := range cases {
			if c.Name != name {
				continue
			}
			w.Header().Set("Content-Type", "text/event-stream")
			flusher, _ := w.(http.Flusher)
			for i, typ := range c.ExpectedTypes {
				fmt.Fprintf(w, "id: %d\ndata: {\"type\":%q}\n\n", i+1, typ)
				if flusher != nil {
					flusher.Flush()
				}
			}
			return
		}
		http.NotFound(w, r)
	}))
	defer upstream.Close()
	u, _ := url.Parse(upstream.URL)
	srv := httptest.NewServer(newRouter(config{token: "sekret", rps: 10000, burst: 10000}, u, quiet()))
	defer srv.Close()

	for _, c := range cases {
		got := replayTypes(t, srv.Client(), srv.URL, "sekret", c)
		if strings.Join(got, "|") != strings.Join(c.ExpectedTypes, "|") {
			t.Fatalf("%s: frames differ\ngot  %v\nwant %v", c.Name, got, c.ExpectedTypes)
		}
	}
}

func TestThousandConcurrentReplays(t *testing.T) {
	cases := loadGolden(t)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		name := r.Header.Get("X-Golden-Case")
		for _, c := range cases {
			if c.Name != name {
				continue
			}
			w.Header().Set("Content-Type", "text/event-stream")
			flusher, _ := w.(http.Flusher)
			for i, typ := range c.ExpectedTypes {
				fmt.Fprintf(w, "id: %d\ndata: {\"type\":%q}\n\n", i+1, typ)
				if flusher != nil {
					flusher.Flush()
				}
			}
			return
		}
		http.NotFound(w, r)
	}))
	defer upstream.Close()
	u, _ := url.Parse(upstream.URL)
	srv := httptest.NewServer(newRouter(config{token: "sekret", rps: 100000, burst: 100000}, u, quiet()))
	defer srv.Close()

	client := &http.Client{Transport: &http.Transport{MaxIdleConnsPerHost: 1000}}
	var wg sync.WaitGroup
	errs := make(chan error, 1000)
	for i := 0; i < 1000; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			c := cases[i%len(cases)]
			got := replayTypes(t, client, srv.URL, "sekret", c)
			if strings.Join(got, "|") != strings.Join(c.ExpectedTypes, "|") {
				errs <- fmt.Errorf("%s: frames differ", c.Name)
			}
		}(i)
	}
	wg.Wait()
	close(errs)
	for err := range errs {
		t.Error(err)
	}
}
