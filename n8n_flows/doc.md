# ayrilma-formu (birleşik workflow)

Dosya: `ayrilma-formu-birlesik.json`. `ayrilma-formu-v2` ve `ayrilma-formu-v3` workflow'larını tek webhook altında birleştirir. `formType` alanına göre iki daldan birine gider. Dallar eski workflow'larla birebir aynıdır.

## Webhook

`POST /webhook/ayrilma-formu`

### Giriş

```json
{
  "formType": "V1",
  "file": "data:application/pdf;base64,JVBERi0...",
  "referenceKey": "5449427/3001",
  "callbackUrl": "https://.../ocr/save-ocr-response",
  "pageRange": "26",
  "distanceThreshold": 2,
  "debug": false
}
```

| Alan | Zorunlu | Dal | Açıklama |
|---|---|---|---|
| `formType` | evet | ikisi | `V1` veya `V2` (boşluk ve büyük/küçük harf önemsiz) |
| `file` | evet | ikisi | Base64 PDF/JPEG/PNG, data URL veya düz base64 |
| `referenceKey` | evet | ikisi | Callback'e aynen döner |
| `callbackUrl` | evet | ikisi | Sonucun POST edileceği adres |
| `pageRange` | hayır | V1 | Orijinal dokümandaki sayfa no (`"26"`, `"2-3"`). Dosya zaten kırpılmışsa ve aralık dışındaysa tüm dosya kullanılır |
| `distanceThreshold` | hayır | V1 | IBAN Levenshtein eşiği, varsayılan `2` (`0` gönderilirse de `2` olur) |
| `debug` | hayır | V1 | `true` ise çıktıya `iban1` eklenir |

### Anlık yanıt

| Durum | HTTP | Gövde |
|---|---|---|
| `V1` | 200 | `{"status":"processing","message":"Request accepted"}` |
| `V2` | 202 | `{"status":"processing","message":"Request accepted"}` |
| Diğer / boş | 400 | `{"status":"error","message":"formType V1 veya V2 olmali"}` |

Asıl sonuç her iki dalda da sonradan `callbackUrl`'e gider.

## Akış

```text
Webhook -> formType Switch
  V1    -> Respond 200 -> Edit Fields (V1) -> DetectMime -> If Pdf
             PDF  -> Extract Pages (:8021) -> Predict (:8021) -> Callback
             diğer ----------------------> Predict (:8021) -> Callback
  V2    -> Edit Fields -> Respond 202 -> OCR Request (vlm, :8002)
             başarısız/boş -> Fallback OCR (lighton, :8002)
           -> QR Reader (:8006) -> Prepare LLM Input -> Convert/structured (:8002)
           -> Fix Structured Encoding -> Fix Types -> Callback (callbackUrl doluysa)
  diğer -> Respond 400
```

## V1: IBAN eşleştirme (eski `ayrilma-formu-v2`)

**Servisler:** `http://10.70.6.165:8021/pdf/extract-pages`, `http://10.70.6.165:8021/predict`

**İş mantığı:**
1. Dosya tipi tespit edilir. PDF ise `pageRange` ile sayfa kesilir.
2. Servis sayfaları OCR'dan geçirir, IBAN içeren sayfayı bulur (`IBAN`, `paparacard`, `Banka Bilgileriniz`).
3. İki IBAN aranır:
   - **Sistem IBAN'ı (`iban1`):** formda basılı olan.
   - **El yazısı IBAN (`iban2_ai`):** "IBAN - Paparacard ile işlem yapılamamaktadır" altındaki kutucuklara yazılan.
   Kurumsal formda ikisi de "KATILIMCI BANKA BİLGİLERİ" bölümünden alınır.
4. Regex bulamazsa VLM (`allianz-vision`) sayfa görüntüsünden okur.
5. IBAN doğrulanır (`TR` + 24 rakam, OCR harf düzeltmesi `S→5`, `O→0`, `I/l→1`, `B→8`).
6. Karşılaştırma (`TR` hariç Levenshtein mesafesi):

| Sistem IBAN | El yazısı IBAN | `iban_match` |
|---|---|---|
| var | var | mesafe ≤ `distanceThreshold` ise `true`, değilse `false` |
| yok | var | `false` |
| var / yok | yok | `null` |

IBAN sayfası hiç bulunamazsa `iban_match: false`, `iban2_ai: ""`.

**Callback:**

```json
{ "referenceKey": "...", "output": { "iban_match": true, "iban2_ai": "TR...", "iban1": "TR..." } }
```

`iban1` yalnız `debug: true` iken gelir. Servis hata verirse:

```json
{ "referenceKey": "...", "output": { "error": "<hata detayı>" } }
```

## V2: Form alan çıkarımı (eski `ayrilma-formu-v3` / Bireysel Kurumsal Ayrılma)

**Servisler:** OCR/VLM `http://10.70.6.60:8002` (`/api/v1/extract/text`, `/api/v1/convert/structured`), QR `http://10.70.6.60:8006/scan-qr`

**İş mantığı:**
1. Form `vlm` ile okunur. Başarısız veya boşsa `lighton` ile tekrar denenir.
2. QR kodu çözülür (formun son sayfasında, virgülle ayrılmış 15 alan: form ailesi `04`/`05`, sözleşme no, sistem IBAN'ı, yaş, hakediş vb.).
3. VLM çıktısı, QR içeriği ve ham OCR metni birlikte `convert/structured`'a gönderilir. Prompt `bireysel_kurumsal_ayrilma_structured`, şema `bireysel_kurumsal_ayrilma_schema` (ikisi de OCR servisinde).
4. Türkçe karakter bozulmaları düzeltilir.
5. `Hakediş Oran - Katılımcı`, `Hakediş Oran - İşveren`, `Kimlik kartından TCKN` string'e çevrilir.
6. `callbackUrl` doluysa sonuç gönderilir.

**Callback:**

```json
{ "referenceKey": "...", "output": { "<alan>": "<değer>", "...": "..." }, "Company": "GENAI" }
```

`output` alanları OCR servisindeki şemaya göre gelir (TCKN, hakediş oranları, IBAN/meslek/işyeri/adres flag'leri vb.).

## Bilinmesi gerekenler

- **Hatalar sessiz:** `Extract Pages`, `Predict`, `QR Reader` ve `Convert/structured` node'larında `onError: continue` açık. Hata olursa akış devam eder:
  - V1: callback `output.error` ile gider.
  - V2: callback boş `output` ile gider.
- **V2'de OCR adımı hata verirse callback hiç gitmez.**
- **Callback'te yeniden deneme yok.**
- **API anahtarı node'larda düz metin.**
- **Import:** workflow pasif gelir. `/ayrilma-formu` yolu başka bir aktif workflow'da kullanılmıyor olmalı.
