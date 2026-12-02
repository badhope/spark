// Fake python worker: instant unary endpoint plus a slow SSE turn, so the
// gateway's own overhead and streaming behaviour can be measured alone.
package main

import (
	"flag"
	"fmt"
	"net/http"
	"time"
)

func main() {
	addr := flag.String("addr", "127.0.0.1:9001", "listen")
	flag.Parse()

	mux := http.NewServeMux()
	mux.HandleFunc("/api/config", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprint(w, `{"workdir":"/root/work"}`)
	})
	mux.HandleFunc("/api/chat/stream", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		f, _ := w.(http.Flusher)
		for i := 0; i < 15; i++ {
			fmt.Fprintf(w, "data:{\"type\":\"text_delta\",\"text\":\"tok%d\"}\n\n", i)
			if f != nil {
				f.Flush()
			}
			time.Sleep(200 * time.Millisecond)
		}
	})
	http.ListenAndServe(*addr, mux)
}
