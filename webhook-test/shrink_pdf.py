"""test_docs/ içindeki PDF'leri n8n 16 MB sınırının altına indirir.

Yöntem sırası:
    1. Ghostscript PATH'teyse (`gs` veya `ghostscript`) → /screen, /ebook, /printer
       preset'leriyle sırayla dener; hedefe düşeni durur.
    2. Yoksa pikepdf + Pillow → image XObject'leri Pillow ile yeniden örnekleyip
       JPEG streame yeniden paketler. linearize=True ile FastWebView uyumlu çıktı.

Bitmap base64, 16-bit JSON sınırı nedeniyle PDF'in payload'ı ~%37 büyür, bu yüzden
varsayılan hedef 12 MB'dır (`--target-mb` ile değiştirilebilir).

Kullanım:
    python3 shrink_pdf.py                       # test_docs/ altındaki tüm PDF'ler
    python3 shrink_pdf.py test_docs/file0.pdf   # tek dosya
    python3 shrink_pdf.py test_docs/file0.pdf --target-mb 8 --quality 60
"""

from __future__ import annotations

import argparse
import io
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_TARGET_MB = 12.0
N8N_BODY_LIMIT_MB = 16.0
GS_PRESETS = ["screen", "ebook", "printer"]


def find_executable(*names: str) -> str | None:
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


def human_bytes(n: int) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}{unit}"


def shrink_with_gs(src: Path, dst: Path, target_bytes: int) -> bool:
    gs_path = find_executable("gs", "ghostscript")
    if gs_path is None:
        return False

    best_tmp: Path | None = None
    for preset in GS_PRESETS:
        tmp = dst.with_name(f"{dst.name}.tmp_{preset}.pdf")
        cmd = [
            gs_path,
            "-sDEVICE=pdfwrite",
            "-dCompatibilityLevel=1.4",
            f"-dPDFSETTINGS=/{preset}",
            "-dDetectDuplicateImages=true",
            "-dCompressFonts=true",
            "-dNOPAUSE",
            "-dQUIET",
            "-dBATCH",
            f"-sOutputFile={tmp}",
            str(src),
        ]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=300)
            if r.returncode != 0:
                print(f"  gs /{preset} exit={r.returncode}")
                if tmp.exists():
                    tmp.unlink()
                continue
        except (subprocess.SubprocessError, OSError) as e:
            print(f"  gs /{preset} hata: {e}")
            if tmp.exists():
                tmp.unlink()
            continue

        if not tmp.exists() or tmp.stat().st_size == 0:
            print(f"  gs /{preset}: boş çıktı")
            if tmp.exists():
                tmp.unlink()
            continue

        size = tmp.stat().st_size
        print(f"  gs /{preset:>7s}: {human_bytes(size)}")
        if best_tmp is not None and best_tmp.exists():
            best_tmp.unlink()
        best_tmp = tmp
        if size <= target_bytes:
            break

    if best_tmp is None:
        return False
    best_tmp.replace(dst)
    return True


def shrink_with_pikepdf(
    src: Path, dst: Path, target_bytes: int, scale: float, quality: int
) -> bool:
    try:
        import pikepdf
        from PIL import Image
    except ImportError as e:
        miss = getattr(e, "name", "?")
        print(f"  pikepdf/Pillow eksik ({miss}) — kurmak için: pip install pikepdf Pillow")
        return False

    work = dst.with_name(dst.name + ".in_progress")
    try:
        with pikepdf.open(src) as pdf:
            total = 0
            for page in pdf.pages:
                resources = page.obj.get("/Resources")
                if resources is None:
                    continue
                xobj_dict = resources.get("/XObject")
                if xobj_dict is None:
                    continue
                for key in list(xobj_dict.keys()):
                    xobj_ref = xobj_dict[key]
                    xobj = xobj_ref.obj if hasattr(xobj_ref, "obj") else xobj_ref
                    if xobj.get("/Subtype") != "/Image":
                        continue
                    try:
                        pdf_img = pikepdf.PdfImage(xobj)
                        pil_img = pdf_img.as_pil_image()
                    except Exception:
                        continue
                    if pil_img.mode not in ("RGB", "L"):
                        try:
                            pil_img = pil_img.convert("RGB")
                        except Exception:
                            continue
                    new_w = max(1, int(pil_img.width * scale))
                    new_h = max(1, int(pil_img.height * scale))
                    if (new_w, new_h) == (pil_img.width, pil_img.height):
                        continue
                    pil_img = pil_img.resize((new_w, new_h), Image.LANCZOS)
                    buf = io.BytesIO()
                    try:
                        pil_img.save(buf, format="JPEG", quality=quality, optimize=True)
                    except Exception:
                        continue
                    new_stream = pikepdf.Stream(pdf, buf.getvalue())
                    new_stream.Type = pikepdf.Name("/XObject")
                    new_stream.Subtype = pikepdf.Name("/Image")
                    new_stream.Width = new_w
                    new_stream.Height = new_h
                    new_stream.ColorSpace = pikepdf.Name("/DeviceRGB")
                    new_stream.BitsPerComponent = 8
                    new_stream.Filter = pikepdf.Name("/DCTDecode")
                    xobj_dict[key] = new_stream
                    total += 1
            print(f"  pikepdf: {total} image yazıldı")
            pdf.save(
                work,
                compress_streams=True,
                object_stream_mode=pikepdf.ObjectStreamMode.generate,
                linearize=True,
            )
    except Exception as e:
        print(f"  pikepdf genel hata: {e}")
        if work.exists():
            work.unlink()
        return False

    if not work.exists():
        return False
    work.replace(dst)
    return True


def iter_pdfs(targets: list[Path]) -> list[Path]:
    out: list[Path] = []
    for t in targets:
        if t.is_file() and t.suffix.lower() == ".pdf":
            out.append(t)
        elif t.is_dir():
            out.extend(
                sorted(p for p in t.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
            )
        else:
            print(f"Atlandı (bulunamadı/değil): {t}", file=sys.stderr)
    return out


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PDF sıkıştırıcı — n8n 16MB body limitini hedefler")
    p.add_argument("targets", nargs="*", type=Path, default=[Path("test_docs")])
    p.add_argument("--target-mb", type=float, default=DEFAULT_TARGET_MB,
                   help=f"Hedef çıktı boyut MB (varsayılan {DEFAULT_TARGET_MB})")
    p.add_argument("--quality", type=int, default=70, help="JPEG kalite 1-95 (pikepdf için)")
    p.add_argument("--scale", type=float, default=0.75, help="Image downsample çarpanı")
    p.add_argument("--suffix", default="_small", help="Çıktı dosya soneki")
    p.add_argument("--overwrite", action="store_true", help="Mevcut _small dosyasını eze")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    target_bytes = int(args.target_mb * 1024 * 1024)
    target_h = human_bytes(target_bytes)
    print(f"Hedef: <={args.target_mb:.1f} MB  (n8n body limit {N8N_BODY_LIMIT_MB:.0f} MB)\n")

    pdfs = iter_pdfs(args.targets)
    if not pdfs:
        print("PDF bulunamadı.")
        return 1

    results: list[tuple[str, str]] = []
    for src in pdfs:
        dst = src.with_name(src.stem + args.suffix + src.suffix)
        if dst.exists() and not args.overwrite:
            print(f"=== {src.name}: {dst.name} zaten var, atlandı ===")
            results.append((src.name, "skip"))
            continue

        initial = src.stat().st_size
        print(f"=== {src.name}: {human_bytes(initial)} → hedef {target_h} ===")

        ok = shrink_with_gs(src, dst, target_bytes)
        engine = "gs"
        if not ok:
            ok = shrink_with_pikepdf(src, dst, target_bytes, args.scale, args.quality)
            engine = "pikepdf"

        if not ok or not dst.exists():
            print(f"  HATA: sıkıştırılamadı.")
            results.append((src.name, "fail"))
            continue

        size = dst.stat().st_size
        ratio = size / initial * 100
        tag = "OK" if size <= target_bytes else "BIG"
        print(f"  → {engine}: {human_bytes(size)}  (%{ratio:.0f} orijinal)  [{tag}]")
        results.append((src.name, tag))

    print("\n=== Özet ===")
    for name, status in results:
        marker = {"OK": "✓ OK", "BIG": "△ BIG", "skip": "— skip", "fail": "✗ FAIL"}.get(
            status, status
        )
        print(f"  {marker:<6s} {name}")

    return 1 if any(s == "fail" for _, s in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
