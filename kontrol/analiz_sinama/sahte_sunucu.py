"""Claude Messages API'sinin akışlı (SSE) yanıtını taklit eden yerel sunucu — uret.py'yi anahtarsız ve ücretsiz sınamak için."""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SENARYO, GELEN, KARAR = [], [], [None]      # KARAR[0]: istek gövdesine bakıp eylem döndüren işlev (tam akış sınaması)

def sse(olay, veri):
    return f"event: {olay}\ndata: {json.dumps(veri, ensure_ascii=False)}\n\n".encode("utf-8")

def olaylar(metin, stop="end_turn", girdi=1000, cikti=500):
    yield sse("message_start", {"type": "message_start", "message": {"id": "msg_sahte", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
              "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": girdi, "output_tokens": 1}}})
    yield sse("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}})
    yield sse("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "imza"}})
    yield sse("content_block_stop", {"type": "content_block_stop", "index": 0})
    yield sse("ping", {"type": "ping"})
    yield sse("content_block_start", {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}})
    for k in range(0, len(metin), 900):
        yield sse("content_block_delta", {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": metin[k:k + 900]}})
    yield sse("content_block_stop", {"type": "content_block_stop", "index": 1})
    yield sse("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": cikti}})
    yield sse("message_stop", {"type": "message_stop"})

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def _parca(self, veri):
        self.wfile.write(f"{len(veri):X}\r\n".encode() + veri + b"\r\n"); self.wfile.flush()
    def do_POST(self):
        govde = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        GELEN.append({"yol": self.path, "beta": self.headers.get("anthropic-beta"), "fallbacks": govde.get("fallbacks"), "stream": govde.get("stream"),
                      "max_tokens": govde.get("max_tokens"), "efor": (govde.get("output_config") or {}).get("effort"),
                      "sema": bool((govde.get("output_config") or {}).get("format")), "ileti": len(govde.get("messages", []))})
        eylem = KARAR[0](govde) if KARAR[0] else SENARYO.pop(0)
        tur = eylem[0]
        if tur in ("400", "529"):
            b = json.dumps({"type": "error", "error": {"type": "invalid_request_error" if tur == "400" else "overloaded_error", "message": "sahte hata"}}).encode()
            self.send_response(int(tur)); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(b)))
            self.end_headers(); self.wfile.write(b); return
        self.send_response(200); self.send_header("content-type", "text/event-stream"); self.send_header("transfer-encoding", "chunked"); self.end_headers()
        if tur == "kop":                                   # yanıtın ortasında bağlantı kopar (bitiş parçası gönderilmez)
            ol = list(olaylar("yarım kalan yanıt"))
            for o in ol[:6]: self._parca(o)
            self.connection.shutdown(2); self.close_connection = True; return
        if tur == "sse_hata":                              # akış ortasında sunucu hatası
            ol = list(olaylar("x"))
            self._parca(ol[0]); self._parca(sse("error", {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}))
            self.wfile.write(b"0\r\n\r\n"); return
        if tur == "bitissiz":                              # akış temiz kapanır ama bitiş bilgisi (stop_reason) hiç gelmez
            ol = list(olaylar("eksik yanıt"))
            for o in ol[:-2]: self._parca(o)
            self.wfile.write(b"0\r\n\r\n"); return
        for o in olaylar(eylem[1], *(eylem[2:3] or ["end_turn"]), **(eylem[3] if len(eylem) > 3 else {})): self._parca(o)
        self.wfile.write(b"0\r\n\r\n")

def baslat():
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}"
