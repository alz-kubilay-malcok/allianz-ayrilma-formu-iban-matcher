"""n8n 2.31.5 webhook test controller.

test_docs/ altındaki tüm belgeler (pdf/jpg/jpeg/png) sırayla webhook'a gönderilir.
n8n 2.x JSON body'yi $json.body altına koyar; webhook hemen ack döner,
asıl IBAN sonucu callbackUrl'e POST edilir.
"""

from __future__ import annotations

import base64
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib import error as urllib_error
from urllib import request as urllib_request
 
# =============================================================================
# CONFIG — burayı doldur
# =============================================================================
N8N_BASE_URL = "https://int-n8n.allianz-tr.local"  # trailing slash yok
WEBHOOK_PATH = "ayrilma-iban-matcher-v2"
# production: workflow published/active  ->  /webhook/<path>
# test: editor'da Listen for Test Event  ->  /webhook-test/<path>
WEBHOOK_MODE = "prod"
# Tam URL verirsen yukarıdaki üç alan yok sayılır
WEBHOOK_URL = "https://int-n8n.allianz-tr.local/webhook-test/ayrilma-iban-matcher-v2"

TEST_DOCS_DIR = "test_docs"
# jpg/jpeg kimlik fotoğrafı; IBAN-matcher testine dahil edilmez.
SUPPORTED_EXTENSIONS = (".pdf", ".jpg", ".jpeg", ".png")
PAGE_RANGE = "0-4"  # "10-12" | "5" | ""
REPORT_FILENAME = "test_report.md"
DISTANCE_THRESHOLD = 2
DEBUG = True
TIMEOUT_SECONDS = 180

# n8n'in ulaşacağı adres. Boşsa bu makinenin LAN IP'si kullanılır.
CALLBACK_URL = ""
CALLBACK_BIND_HOST = "0.0.0.0"
CALLBACK_BIND_PORT = 8765
# =============================================================================

MIME_TYPES = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}

N8N_PAYLOAD_LIMIT_BYTES = 16 * 1024 * 1024
SCRIPT_DIR = Path(__file__).resolve().parent
_callback_event = threading.Event()
_callback_payload: dict | None = None
 
 
def _guess_lan_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.70.6.165", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()
 
 
def _build_callback_url() -> str:
    if CALLBACK_URL.strip():
        return CALLBACK_URL.strip()
    return f"http://{_guess_lan_ip()}:{CALLBACK_BIND_PORT}/callback"
 
 
def _build_webhook_url() -> str:
    if WEBHOOK_URL.strip():
        return WEBHOOK_URL.strip().rstrip("/")
    base = N8N_BASE_URL.strip().rstrip("/")
    path = WEBHOOK_PATH.strip().lstrip("/")
    prefix = "webhook-test" if WEBHOOK_MODE.strip().lower() == "test" else "webhook"
    return f"{base}/{prefix}/{path}"
 
 
class CallbackHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"[callback] {self.address_string()} - {format % args}")
 
    def do_POST(self):
        global _callback_payload
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            _callback_payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            _callback_payload = {"raw": raw.decode("utf-8", errors="replace")}
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok": true}')
        _callback_event.set()
 
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status": "listening"}')
 
 
def _read_file_data_url(file_path: Path) -> str:
    mime = MIME_TYPES.get(file_path.suffix.lower(), "application/octet-stream")
    payload = base64.b64encode(file_path.read_bytes()).decode("utf-8")
    return f"data:{mime};base64,{payload}"


def _list_test_docs() -> list[Path]:
    docs_dir = SCRIPT_DIR / TEST_DOCS_DIR
    if not docs_dir.is_dir():
        return []
    return sorted(
        p for p in docs_dir.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )
 
 
def _prompt_pick_doc(docs: list[Path]) -> list[Path]:
    if len(docs) == 1:
        return docs

    print("\ntest_docs altındaki dosyalar:")
    for idx, doc in enumerate(docs, start=1):
        print(f"  {idx:2d}) {doc.name} ({doc.stat().st_size} bytes)")
    print("   q) çıkış")

    while True:
        try:
            choice = input(f"Dosya seçin [1-{len(docs)} | q]: ").strip().lower()
        except EOFError:
            return []
        if choice in {"q", "quit", "exit"}:
            return []
        if not choice.isdigit():
            print("Geçersiz giriş, tekrar deneyin.")
            continue
        pick = int(choice)
        if 1 <= pick <= len(docs):
            return [docs[pick - 1]]
        print("Aralık dışı, tekrar deneyin.")


def _is_ack(payload) -> bool:
    if not isinstance(payload, dict):
        return False
    message = str(payload.get("message") or "")
    status = str(payload.get("status") or "")
    return status == "processing" or "got started" in message.lower() or "Request accepted" in message
 
 
def _post_json(url: str, body: dict, timeout: int) -> tuple[int, dict | str]:
    data = json.dumps(body).encode("utf-8")
    req = urllib_request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "ayrilma-iban-webhook-test/2.31.5",
        },
        method="POST",
    )
    try:
        with urllib_request.urlopen(req, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            try:
                return response.status, json.loads(raw)
            except json.JSONDecodeError:
                return response.status, raw
    except urllib_error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw
 
 
def _print_n8n_hint(status: int, webhook_url: str) -> None:
    if status == 404:
        if "/webhook-test/" in webhook_url:
            print("n8n 2.31.5: test URL sadece editor'da 'Listen for Test Event' açıkken çalışır.")
        else:
            print("n8n 2.31.5: production URL için workflow Publish/Active olmalı.")
            print("Path: POST /webhook/ayrilma-iban-matcher-v2")
    elif status == 413:
        print("n8n default JSON limit 16MB. Self-host'ta N8N_PAYLOAD_SIZE_MAX artırılabilir.")
 
 
def _run_one(doc_path: Path, webhook_url: str, callback_url: str) -> dict:
    global _callback_payload

    file_data_url = _read_file_data_url(doc_path)
    approx_bytes = len(file_data_url.encode("utf-8"))
    if approx_bytes > N8N_PAYLOAD_LIMIT_BYTES:
        print(
            f"Uyarı: payload ~{approx_bytes / (1024 * 1024):.1f}MB, "
            "n8n 2.31.5 default limiti 16MB (N8N_PAYLOAD_SIZE_MAX)."
        )

    reference_key = f"webhook-test-{int(time.time())}"
    body = {
        "file": file_data_url,
        "referenceKey": reference_key,
        "callbackUrl": callback_url,
        "distanceThreshold": DISTANCE_THRESHOLD,
        "debug": DEBUG,
        "pageRange": PAGE_RANGE,
    }

    print(f"\n=== {doc_path.name} ({doc_path.stat().st_size} bytes) ===")
    print(f"referenceKey : {reference_key}")
    print("Webhook'a POST atılıyor...")

    _callback_event.clear()
    _callback_payload = None

    result = {
        "file": doc_path.name,
        "size_bytes": doc_path.stat().st_size,
        "reference_key": reference_key,
        "webhook_status": None,
        "outcome": "error",
        "elapsed_seconds": None,
        "callback": None,
    }
    started_at = time.time()

    try:
        status, accept = _post_json(webhook_url, body, timeout=60)
    except Exception as exc:
        print(f"Webhook çağrısı başarısız: {exc}")
        result["error"] = str(exc)
        return result

    result["webhook_status"] = status
    print(f"Webhook HTTP {status}:")
    print(json.dumps(accept, ensure_ascii=False, indent=2) if isinstance(accept, dict) else accept)

    if status >= 400:
        _print_n8n_hint(status, webhook_url)
        result["error"] = accept if isinstance(accept, str) else json.dumps(accept, ensure_ascii=False)
        return result

    if not _is_ack(accept) and status != 200:
        print("Beklenmeyen ack. n8n 2.31.5 Immediately mode 'Workflow got started.' veya custom processing JSON döner.")
        result["error"] = "Beklenmeyen ack"
        return result

    print(f"Callback bekleniyor ({TIMEOUT_SECONDS}s)...")
    got = _callback_event.wait(timeout=TIMEOUT_SECONDS)
    result["elapsed_seconds"] = round(time.time() - started_at, 1)

    if not got:
        print("Timeout: n8n callback atmadı.")
        print("Kontrol: workflow published mi, CALLBACK_URL n8n'den erişilebilir mi, pageRange doğru mu.")
        result["outcome"] = "timeout"
        return result

    print("Callback:")
    print(json.dumps(_callback_payload, ensure_ascii=False, indent=2))
    result["outcome"] = "ok"
    result["callback"] = _callback_payload
    return result


def _format_callback_summary(callback: dict | None) -> str:
    if not callback:
        return "-"
    output = callback.get("output") if isinstance(callback, dict) else None
    if isinstance(output, dict) and output:
        return "<br>".join(f"**{k}**: {v}" for k, v in output.items())
    return json.dumps(callback, ensure_ascii=False)


def _write_markdown_report(results: list[dict], webhook_url: str) -> Path:
    report_path = SCRIPT_DIR / REPORT_FILENAME
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    ok_count = sum(1 for r in results if r["outcome"] == "ok")

    lines = [
        "# Ayrılma IBAN Matcher — Webhook Test Raporu",
        "",
        f"- **Tarih**: {timestamp}",
        f"- **Webhook**: `{webhook_url}`",
        f"- **Sonuç**: {ok_count}/{len(results)} test başarılı",
        "",
        "| Dosya | Durum | HTTP | Süre (sn) | Referans Key | Callback Özeti |",
        "|---|---|---|---|---|---|",
    ]

    status_labels = {"ok": "✅ Başarılı", "timeout": "⏱️ Timeout", "error": "❌ Hata"}
    for r in results:
        summary = _format_callback_summary(r.get("callback")) if r["outcome"] == "ok" else (r.get("error") or "-")
        lines.append(
            f"| {r['file']} | {status_labels.get(r['outcome'], r['outcome'])} | "
            f"{r['webhook_status'] if r['webhook_status'] is not None else '-'} | "
            f"{r['elapsed_seconds'] if r['elapsed_seconds'] is not None else '-'} | "
            f"`{r['reference_key']}` | {summary} |"
        )

    lines.append("")
    lines.append(
        "> Not: test_docs/ altındaki tüm desteklenen formatlar (pdf / jpg / jpeg / png) test edilmiştir."
    )

    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


def main() -> int:
    docs = _list_test_docs()
    if not docs:
        print(f"test_docs bulunamadı veya boş: {SCRIPT_DIR / TEST_DOCS_DIR}")
        print(f"Desteklenen uzantılar: {', '.join(SUPPORTED_EXTENSIONS)}")
        return 1

    docs = _prompt_pick_doc(docs)
    if not docs:
        print("Hiçbir dosya seçilmedi, çıkılıyor.")
        return 1

    webhook_url = _build_webhook_url()
    callback_url = _build_callback_url()

    print(f"n8n          : 2.31.5")
    print(f"Mode         : {WEBHOOK_MODE}")
    print(f"Webhook      : {webhook_url}")
    print(f"Callback     : {callback_url}")
    print(f"pageRange    : {PAGE_RANGE or '(all pages)'}")
    print(f"test_docs    : {len(docs)} dosya bulundu -> {', '.join(p.name for p in docs)}")

    server = ThreadingHTTPServer((CALLBACK_BIND_HOST, CALLBACK_BIND_PORT), CallbackHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    results: list[dict] = []
    try:
        for doc_path in docs:
            results.append(_run_one(doc_path, webhook_url, callback_url))
    finally:
        server.shutdown()

    print("\n=== Özet ===")
    for r in results:
        print(f"{r['outcome']:>8} - {r['file']}")

    report_path = _write_markdown_report(results, webhook_url)
    print(f"\nRapor yazıldı: {report_path}")

    return 0 if all(r["outcome"] == "ok" for r in results) else 1
 
 
if __name__ == "__main__":
    raise SystemExit(main())