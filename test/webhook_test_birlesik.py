"""Birlesik ayrilma-formu webhook test controller.

test/ altindaki belgeler (pdf/jpg/jpeg/png) webhook'a formType ile birlikte
gonderilir. n8n JSON body'yi $json.body altina koyar; webhook hemen ack doner,
asil sonuc callbackUrl'e POST edilir.

Kullanim:
    python webhook_test_birlesik.py                 # tum dosyalar, V1
    python webhook_test_birlesik.py --form-type V2  # V2 dali
    python webhook_test_birlesik.py --files 9574950.pdf ayrilma-problemli.pdf
    python webhook_test_birlesik.py --page-range 26 --debug
"""

from __future__ import annotations

import argparse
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
# CONFIG
# =============================================================================
WEBHOOK_URL = "https://genai-workflows.allianz-tr.local/webhook/ayrilma-formu"

TEST_DOCS_DIR = str(Path(__file__).resolve().parent)  # test/
SUPPORTED_EXTENSIONS = (".pdf", ".jpg", ".jpeg", ".png")

PAGE_RANGE = ""            # "26" | "2-3" | "" (tum dosya)
DISTANCE_THRESHOLD = 2
DEBUG = True
TIMEOUT_SECONDS = 180

# n8n'in ulasacagi callback adresi. Bos bu makinenin LAN IP'si kullanilir.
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


def _build_callback_url(override: str = "") -> str:
    if override.strip():
        return override.strip()
    if CALLBACK_URL.strip():
        return CALLBACK_URL.strip()
    return f"http://{_guess_lan_ip()}:{CALLBACK_BIND_PORT}/callback"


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
    docs_dir = Path(TEST_DOCS_DIR)
    if not docs_dir.is_dir():
        return []
    return sorted(
        p for p in docs_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )


def _is_ack(payload) -> bool:
    if not isinstance(payload, dict):
        return False
    message = str(payload.get("message") or "")
    status = str(payload.get("status") or "")
    return status == "processing" or "Request accepted" in message


def _post_json(url: str, body: dict, timeout: int) -> tuple[int, dict | str]:
    data = json.dumps(body).encode("utf-8")
    req = urllib_request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "ayrilma-formu-birlesik-test/1.0",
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


def _run_one(doc_path: Path, webhook_url: str, callback_url: str,
             form_type: str, page_range: str) -> dict:
    global _callback_payload

    file_data_url = _read_file_data_url(doc_path)
    approx_bytes = len(file_data_url.encode("utf-8"))
    if approx_bytes > N8N_PAYLOAD_LIMIT_BYTES:
        print(
            f"Uyarı: payload ~{approx_bytes / (1024 * 1024):.1f}MB, "
            "n8n default limiti 16MB (N8N_PAYLOAD_SIZE_MAX)."
        )

    reference_key = f"birlesik-test-{int(time.time())}"
    body: dict = {
        "formType": form_type,
        "file": file_data_url,
        "referenceKey": reference_key,
        "callbackUrl": callback_url,
    }
    if form_type == "V1":
        body["distanceThreshold"] = DISTANCE_THRESHOLD
        body["debug"] = DEBUG
        if page_range:
            body["pageRange"] = page_range

    print(f"\n=== {doc_path.name} ({doc_path.stat().st_size} bytes) [{form_type}] ===")
    print(f"referenceKey : {reference_key}")
    print("Webhook'a POST atılıyor...")

    _callback_event.clear()
    _callback_payload = None

    result = {
        "file": doc_path.name,
        "form_type": form_type,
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
        result["error"] = accept if isinstance(accept, str) else json.dumps(accept, ensure_ascii=False)
        return result

    if not _is_ack(accept):
        print("Beklenmeyen ack.")
        result["error"] = "Beklenmeyen ack"
        return result

    print(f"Callback bekleniyor ({TIMEOUT_SECONDS}s)...")
    got = _callback_event.wait(timeout=TIMEOUT_SECONDS)
    result["elapsed_seconds"] = round(time.time() - started_at, 1)

    if not got:
        print("Timeout: n8n callback atmadı.")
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


def _write_markdown_report(results: list[dict], webhook_url: str, form_type: str) -> Path:
    report_path = Path(TEST_DOCS_DIR) / "test_report_birlesik.md"
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    ok_count = sum(1 for r in results if r["outcome"] == "ok")

    lines = [
        "# Ayrılma Formu (Birleşik) — Webhook Test Raporu",
        "",
        f"- **Tarih**: {timestamp}",
        f"- **Webhook**: `{webhook_url}`",
        f"- **formType**: {form_type}",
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
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Birlesik ayrilma-formu webhook testi")
    parser.add_argument("--form-type", default="V1", choices=["V1", "V2"], help="formType (varsayilan V1)")
    parser.add_argument("--files", nargs="*", default=None, help="Test edilecek dosya adlari (bos = tumu)")
    parser.add_argument("--page-range", default=PAGE_RANGE, help="V1 pageRange (orn: 26, 2-3)")
    parser.add_argument("--webhook", default=WEBHOOK_URL, help="Webhook URL")
    parser.add_argument("--callback-url", default=CALLBACK_URL, help="Callback URL (bos = LAN IP)")
    args = parser.parse_args()

    docs = _list_test_docs()
    if not docs:
        print(f"test dosyasi bulunamadi: {TEST_DOCS_DIR}")
        return 1

    if args.files:
        wanted = {f.lower() for f in args.files}
        docs = [d for d in docs if d.name.lower() in wanted]
        if not docs:
            print("Secilen dosyalar bulunamadi.")
            return 1

    webhook_url = args.webhook.rstrip("/")
    callback_url = _build_callback_url(args.callback_url)

    print(f"Webhook      : {webhook_url}")
    print(f"formType     : {args.form_type}")
    print(f"Callback     : {callback_url}")
    print(f"pageRange    : {args.page_range or '(tum dosya)'}")
    print(f"test_docs    : {len(docs)} dosya -> {', '.join(p.name for p in docs)}")

    server = ThreadingHTTPServer((CALLBACK_BIND_HOST, CALLBACK_BIND_PORT), CallbackHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    results: list[dict] = []
    try:
        for doc_path in docs:
            results.append(_run_one(doc_path, webhook_url, callback_url,
                                    args.form_type, args.page_range))
    finally:
        server.shutdown()

    print("\n=== Özet ===")
    for r in results:
        print(f"{r['outcome']:>8} - {r['file']}")

    report_path = _write_markdown_report(results, webhook_url, args.form_type)
    print(f"\nRapor yazildi: {report_path}")

    return 0 if all(r["outcome"] == "ok" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
