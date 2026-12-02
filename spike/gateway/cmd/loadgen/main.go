package main

import (
	"flag"
	"fmt"
	"io"
	"net/http"
	"sort"
	"sync"
	"sync/atomic"
	"time"
)

func main() {
	url := flag.String("url", "http://127.0.0.1:8081/api/config", "target")
	token := flag.String("token", "sekret", "device token")
	n := flag.Int("n", 1000, "requests")
	c := flag.Int("c", 100, "concurrency")
	mode := flag.String("mode", "http", "http | sse")
	hold := flag.Duration("hold", 3*time.Second, "how long to hold SSE streams")
	flag.Parse()

	client := &http.Client{Transport: &http.Transport{MaxIdleConnsPerHost: *c, MaxConnsPerHost: 0}}
	if *mode == "sse" {
		runSSE(client, *url, *token, *n, *hold)
		return
	}

	var ok, failed atomic.Int64
	lat := make([]time.Duration, 0, *n)
	var mu sync.Mutex
	jobs := make(chan struct{}, *n)
	for i := 0; i < *n; i++ {
		jobs <- struct{}{}
	}
	close(jobs)

	start := time.Now()
	var wg sync.WaitGroup
	for i := 0; i < *c; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for range jobs {
				t0 := time.Now()
				req, _ := http.NewRequest(http.MethodGet, *url, nil)
				req.Header.Set("X-Spark-Token", *token)
				resp, err := client.Do(req)
				if err != nil || resp.StatusCode != 200 {
					failed.Add(1)
					if resp != nil {
						resp.Body.Close()
					}
					continue
				}
				io.Copy(io.Discard, resp.Body)
				resp.Body.Close()
				ok.Add(1)
				mu.Lock()
				lat = append(lat, time.Since(t0))
				mu.Unlock()
			}
		}()
	}
	wg.Wait()
	elapsed := time.Since(start)
	sort.Slice(lat, func(i, j int) bool { return lat[i] < lat[j] })
	p := func(q float64) time.Duration {
		if len(lat) == 0 {
			return 0
		}
		i := int(float64(len(lat)-1) * q)
		return lat[i]
	}
	fmt.Printf("mode=http n=%d c=%d ok=%d fail=%d total=%v rps=%.0f p50=%v p95=%v p99=%v\n",
		*n, *c, ok.Load(), failed.Load(), elapsed.Round(time.Millisecond),
		float64(*n)/elapsed.Seconds(), p(0.50).Round(time.Microsecond), p(0.95).Round(time.Microsecond), p(0.99).Round(time.Microsecond))
}

func runSSE(client *http.Client, url, token string, n int, hold time.Duration) {
	var ok, failed atomic.Int64
	var bytes atomic.Int64
	start := time.Now()
	var wg sync.WaitGroup
	for i := 0; i < n; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			req, _ := http.NewRequest(http.MethodGet, url, nil)
			req.Header.Set("X-Spark-Token", token)
			resp, err := client.Do(req)
			if err != nil || resp.StatusCode != 200 {
				failed.Add(1)
				if resp != nil {
					resp.Body.Close()
				}
				return
			}
			ok.Add(1)
			stop := make(chan struct{})
			go func() {
				time.Sleep(hold)
				resp.Body.Close()
				close(stop)
			}()
			buf := make([]byte, 4096)
			for {
				nr, err := resp.Body.Read(buf)
				bytes.Add(int64(nr))
				if err != nil {
					break
				}
			}
			<-stop
		}()
	}
	wg.Wait()
	fmt.Printf("mode=sse connections=%d ok=%d fail=%d held=%v bytes=%d\n",
		n, ok.Load(), failed.Load(), time.Since(start).Round(time.Millisecond), bytes.Load())
}
