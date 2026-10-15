# Workflow ve servis mantığı (tek Python servisine taşıma için)

Amaç: `Bireysel Kurumsal Ayrılma` ve `ayrilma-formu-v2` n8n workflow'larının, `v1_ibanmatcher` ve `v2` Python servislerinin bugünkü davranışını tek yerde, birebir yazmak. Bu davranış önce tek bir Python servisine taşınacak (davranış korunarak), sonra hexagonal mimariye geçilecek.

Kaynaklar:
- `n8n_flows/Bireysel Kurumsal Ayrılma (2).json` (16 node)
- `n8n_flows/ayrilma-formu-v2 (2).json` (7 node)
- `v1_ibanmatcher/` (IBAN eşleştirici, FastAPI, port 8021)
- `v2/` (QR okuyucu, FastAPI, port 8006)

İşaretler: **[Bugün]** kodda/workflow'da gerçekten olan davranış. **[Karar]** taşırken seçim gerektiren nokta. **[Hedef]** önceki konuşmalarda alınan karar (plan.md, sorular.md).

---

## 1. Genel resim

İki ayrı iş akışı var. İkisi de aynı dış sözleşmeyle çalışıyor: webhook ile dosya alır, hemen 202/kabul döner, işi arka planda yapar, sonucu `callbackUrl`'e POST eder.

| | `Bireysel Kurumsal Ayrılma` | `ayrilma-formu-v2` |
|---|---|---|
| Webhook yolu | `bireysel_kurumsal_ayrilma_IDP_test` | `ayrilma-iban-matcher-v2` |
| Ne yapar | Ayrılma formundan tüm alanları çıkarır (TCKN, hakediş oranları, flag'ler vb.) | Yalnız IBAN eşleştirir (sistem IBAN'ı ile kutucuklu el yazısı IBAN) |
| Dış servisler | OCR/VLM servisi (`:8002`), QR servisi (`:8006`) | `v1` servisi (`:8021`: `/pdf/extract-pages`, `/predict`) |
| Callback gövdesi | `{ referenceKey, output, Company: "GENAI" }` | `{ referenceKey, output }` veya hatada `output: { error }` |
| `output` içeriği | Şeması OCR servisinde (repoda yok), düz key-value | `{ iban_match, iban2_ai[, iban1] }` |

Hedef: tek servis, tek giriş, tek callback zarfı. Giriş JSON'unda `formType: "V1" | "V2"` iki dalı belirleyecek (bkz. 8). Sınıflandırıcı VLM ve `document_type` yok.

---

## 2. Giriş sözleşmesi

### 2.1 Bireysel Kurumsal Ayrılma (Webhook `POST`)

Alanlar `Edit Fields` node'unda `$json.X || $json.body.X` ile okunuyor:

| Alan | Anlam |
|---|---|
| `file` | Base64 dosya (data URL veya düz base64) |
| `referenceKey` | İşlem anahtarı, callback'e aynen döner |
| `callbackUrl` | Sonucun POST edileceği adres |

`pageRange` bu workflow'da okunmuyor. Dosya OCR servisine olduğu gibi gidiyor.

### 2.2 ayrilma-formu-v2 (Webhook `POST`)

| Alan | Varsayılan | Not |
|---|---|---|
| `file` | `''` | `toString()` ile string'e çevrilir |
| `referenceKey` | | |
| `callbackUrl` | | |
| `distanceThreshold` | `2` | `Number(x \|\| 2)`: **0 gönderilirse 2 olur** (falsy). [Karar] |
| `debug` | `false` | `true` ise çıktıya `iban1` eklenir |
| `pageRange` | `''` | Örn. `"26"`, `"2-3"`. Anlamı için bkz. 5.2 |

### 2.3 Hedef giriş

```json
{
  "file": "data:application/pdf;base64,...",
  "referenceKey": "5449427/3001",
  "callbackUrl": "https://.../ocr-api-gateway/ocr/save-ocr-response",
  "pageRange": "26",
  "formType": "V1",
  "distanceThreshold": 2,
  "debug": false
}
```

`formType` eksik/geçersizse davranış henüz belli değil (sorular.md C).

---

## 3. Bireysel Kurumsal Ayrılma: akış adım adım

```text
Webhook
 -> Edit Fields            (file, referenceKey, callbackUrl)
 -> Respond to Webhook     (202 {status: processing})
 -> OCR Request            (vlm)           timeout 40 sn, hata yutulmuyor
 -> If                     (status==success && text dolu)
      true  -> QR Reader Service
      false -> Fallback OCR Request (lighton) -> QR Reader Service
 -> QR Reader Service      (onError: continue)  timeout 30 sn
 -> Prepare LLM Input
 -> Fix OCR Encoding       (fiilen etkisiz)
 -> Convert/structured     (onError: continue)  timeout 40 sn
 -> Fix Structured Encoding
 -> Fix Types
 -> Edit Fields1           (Company=GENAI, ReferenceKey, callbackUrl)
 -> If1                    (callbackUrl dolu mu)
      true  -> HTTP Request1 (callback POST)
      false -> Edit Fields2  (hiçbir yere gitmiyor)
```

### 3.1 OCR Request / Fallback

- `POST http://10.70.6.60:8002/api/v1/extract/text`
- Gövde: `{ file, ocr_tool: "vlm", promptName: "bireysel_kurumsal_ayrilma" }`. Başlık: `LiteLLM-API-Key` (düz metin, workflow'da gömülü; bkz. 10).
- Başarı koşulu: `status == "success"` **ve** `text` boş değil. Değilse aynı istek `ocr_tool: "lighton"` ile tekrarlanır. Fallback'in de sonucu `If`'e geri sorulmaz, direkt devam edilir.
- [Bugün] `OCR Request` ve `Fallback` node'larında `onError` yok. HTTP hata/timeout olursa execution düşer, **callback hiç gitmez**. Rapordaki "okunabilen ATF yok" (123) ve "60 dakikada cevap gelmedi" (3) kayıtları bu tür sessiz düşüşlerle uyumlu, ama sebep bu veriden kanıtlanamıyor.
- Dönen `text` iki parçalı: `VLM çıktısı + "\nFULL_TEXT_OCR:" + ham OCR metni`.

### 3.2 QR Reader Service

- `POST http://10.70.6.60:8006/scan-qr`, gövde `{ base64_data: file }` (tüm dosya).
- `onError: continue`: servis düşerse akış QR'sız devam eder.
- Çalışma mantığı bkz. 6.

### 3.3 Prepare LLM Input

Üç alan üretir:

| Alan | Kaynak |
|---|---|
| `vlm_text` | OCR metninin `"\nFULL_TEXT_OCR:"`'dan önceki kısmı |
| `raw_ocr_text` | `"\nFULL_TEXT_OCR:"`'dan sonraki kısım, `trim` |
| `qr_data` | `qr_prompt_text \|\| qr_data \|\| data \|\| result \|\| text \|\| ''` (ilk dolu olan) |

Not: OCR metni `If` node'undan, yoksa `Fallback` node'undan alınır.

### 3.4 Fix OCR Encoding

[Bugün] Bu node `output` / `structured_data` alanlarını düzeltmeye çalışıyor, ama o noktada item'da bu alanlar yok (yalnız `vlm_text`, `qr_data`, `raw_ocr_text`). **Fiilen hiçbir şey yapmıyor.**

### 3.5 Convert/structured (alan çıkarımı)

- `POST http://10.70.6.60:8002/api/v1/convert/structured`
- Form gövdesi:
  - `text`:
    ```text
    VLM_OUTPUT:
    <vlm_text>

    QR_DECODED_DATA:
    <qr_data>

    FULL_TEXT_OCR:
    <raw_ocr_text>
    ```
  - `schemaName = bireysel_kurumsal_ayrilma_schema`
  - `text_mode = allianz-text`
  - `promptName = bireysel_kurumsal_ayrilma_structured`
- Yanıt `structured_data.output` içinde. Bu, bir sonraki node'da `output`'a taşınır.
- `onError: continue`: hata olursa `output` hiç oluşmaz, aşağıdaki node'lar boş `output` ile callback atar. **Hata callback'e hata olarak yansımaz.** [Karar]
- Prompt ve şema metinleri OCR servisinde, **repoda yok**. Alan adlarının DYS ile birebir kalması gerek.

### 3.6 Fix Structured Encoding

- `structured_data.output` varsa `output`'a kopyalanır, `structured_data` silinir.
- `output` nesnesinde **üst seviye** her anahtar ve her **string** değer `fixTurkish` ile düzeltilir. İç içe nesne/dizi ve sayılar dokunulmaz.
- `fixTurkish`, bozuk (CJK) karakterleri Türkçe karşılığına çevirir. Tablo:

| Bozuk | Doğru | Bozuk | Doğru |
|---|---|---|---|
| `\u964c` | İ | `\u9693` | İ |
| `\u8266` | Ş | `\u9694` | Ş |
| `\u813a` | Ü | `\u9697` | Ü |
| `\u81d1` | Ğ | `\u9aaa` | Ğ |
| `\u8c0b` | ı | `\u9675` | ı |
| `\u7709` | ü | `\u9685` | ü |
| `\u679a` | ö | `\u967f` | ö |
| `\u83bd` | ç | `\u967e` | ç |
| `\u8267` | ş | `\u9690` | ş |
| `\u81d2` | ğ | `\u968f` | ğ |
| `\u8130` | Ö | `\u9676` | Ö |
| `\u811f` | Ç | `\u9677` | Ç |
| `\u8117` | Â | | |
| `\u8292` | â | | |

  (İlk node 14 eşleme içeriyor, ikinci node 26. Etkili olan ikincisi.)
- [Karar] OCR servisi kalkıp VLM doğrudan çağrılınca bu bozulmanın devam edip etmediği test edilmeli. Devam etmiyorsa tablo atılır. Edilmezse adapter seviyesinde güvenlik ağı olarak kalır.

### 3.7 Fix Types

`output` içinde şu üç alan, `null`/`undefined` değilse **string'e** çevrilir:

- `Hakediş Oran - Katılımcı`
- `Hakediş Oran - İşveren`
- `Kimlik kartından TCKN`

Sayı gelirse metne çevrilir (`100.0` zaten JS'te `100`, Python'da `100.0` olur: `"100"` istenir). Diğer alanlar (boolean flag'ler) olduğu gibi kalır. DYS bu alanların string olmasını bekliyor.

### 3.8 Callback

- `Edit Fields1`: `Company = "GENAI"` sabit, `ReferenceKey`, `callbackUrl` `Edit Fields`'tan alınır.
- `If1`: `callbackUrl` boş değilse `POST callbackUrl`:
  ```json
  { "referenceKey": "...", "output": { ... }, "Company": "GENAI" }
  ```
  Başlık: `Content-Type: application/json`. Kimlik doğrulama, yeniden deneme, zaman aşımı ayarı yok.
- `callbackUrl` boşsa `Edit Fields2` çalışır ama sonuç hiçbir yere gitmez (202 zaten döndü). Pratikte sonuç kaybolur.
- Callback'in kendisi başarısız olursa yeniden deneme yok.

---

## 4. ayrilma-formu-v2: akış adım adım

```text
Webhook (yanıt: {status: processing})
 -> Edit Fields     (file, referenceKey, callbackUrl, distanceThreshold, debug, pageRange)
 -> DetectMime      (Code)
 -> If Pdf
      true  -> Extract Pages (v1 /pdf/extract-pages, onError: continue) -> Predict
      false -> Predict
 -> Predict         (v1 /predict, onError: continue)
 -> Callback
```

### 4.1 DetectMime

- `data:` önekini ayırır, `,` sonrası payload'u alır, boşlukları siler.
- Base64 önekinden tür bulur (`JVBERi` PDF, `/9j/` JPEG, `iVBORw0KGgo` PNG). Bulunamazsa data URL başlığındaki MIME'a bakar.
- Çıktı: `file` (`data:<mime>;base64,<payload>`, yeniden yazılmış), `fileKind` (`pdf` / `image` / `unknown`), `mimeType`.
- Not: Aynı tespit `v1/core/files.py` içinde de var (bayt sihirli sayıları ile). Taşırken tek yerde olmalı.

### 4.2 Extract Pages

- `POST /pdf/extract-pages` gövde `{ file, page_range, reference_key }`.
- Yanıt: `{ file, page_count, source_page_count, page_range }`. `file` kırpılmış PDF'in data URL'i.
- Mantığı bkz. 5.2.
- [Bugün] `onError: continue`: hata olursa `file` alanı gelmez, `Predict` yanlış girdiyle çağrılır ve asıl hata kaybolur (eski `Empty file payload` 400'ünün sebebi buydu).

### 4.3 Predict

- `POST /predict` gövde `{ reference_key, file_base64, distance_threshold, debug }`.
- `file_base64` kaynağı: PDF'te `Extract Pages` yanıtındaki `file`, değilse `DetectMime`'dan gelen `file`.
- Mantık bkz. 5.1.

### 4.4 Callback

- `POST callbackUrl`:
  ```json
  { "referenceKey": "...", "output": <output> }
  ```
  `output` yoksa (Predict hatası): `{ "error": detail || message || "request_failed" }`.
- `Company` yok. [Karar] İki yolun zarfı farklı. Tek servis bunu birleştirmeli ya da `formType`'a göre ayırmalı.

---

## 5. v1_ibanmatcher: mantık

### 5.1 `/predict` (IBAN eşleştirme)

```text
decode_file_data
 -> (pdf/image değilse 400)
 -> OCR: PDF ise her sayfayı PNG'ye çevir (pdf2image, 300 dpi), her sayfayı OCR servisine ayrı ayrı gönder (lighton, ardışık)
         resimse tek çağrı
 -> sayfa markdown listesi (md_total_content)
 -> IBAN sayfalarını bul
 -> bölüm tespiti (kurumsal / bireysel)
 -> regex ile IBAN aday çıkarımı
 -> eksikse VLM yedeği
 -> karşılaştırma -> output
```

**a. Dosya çözme (`core/files.py`).** `file_data` boşsa `400 Empty file payload`. Data URL başlığı ayrılır, base64 normalize edilir (`-`→`+`, `_`→`/`, padding), decode edilir. Tür önce baytlardan (`%PDF`, PNG, JPEG), sonra base64 önekinden, en son data URL başlığından bulunur. Hiçbiri olmazsa `400`.

**b. Metin çıkarma (`core/ocr.py`).** OCR servisi yanıtından markdown parçaları özyinelemeli toplanır (tercih sırası: `md_content`, `markdown`, `markdown_file`, `md`, `text`, `content`, `result`, `data`, `pages`, `results`). Gömülü base64 görseller (`![..](data:image..)`, `<img src="data:...">`) silinir. Hata: HTTP hatası, ulaşılamama, JSON olmayan yanıt `502`. OCR zaman aşımı 120 sn.

**c. İlgili sayfalar.** Regex `\b(IBAN|paparacard|Banka Bilgileriniz)\b`, büyük/küçük harf duyarsız. Eşleşen sayfa yoksa:
```json
{ "output": { "iban_match": false, "iban2_ai": "" } }
```
(Not: `iban2_ai` burada `""`, başka yerde `null`. [Karar])

**d. Bölüm tespiti.**
- *Kurumsal*: sayfa metninde `KATILIMCI ... İŞVEREN BANKA BİLGİLERİ` aralığı bulunursa (`(KAT.L.MC..*?)(?=..VEREN\sBANKA\sB.LG.LER.)`, DOTALL, IGNORECASE). Katılımcı kısmındaki geçerli IBAN adayları `digital_ibans`'a eklenir. `boxed_ibans` regex ile hiç doldurulmaz, bu yüzden **kurumsalda VLM yedeği her zaman çalışır**.
- *Bireysel*:
  - `digital`: `paparacard`'tan önceki metindeki ilk geçerli IBAN (`^.*?papar[ao]?`).
  - `boxed`: `paparacard` ile `nakit ihtiyacı` arasındaki metindeki ilk geçerli IBAN.
  - Yani sistem IBAN'ı sayfanın üstündeki basılı IBAN, kutucuklu el yazılı olan Paparacard satırının altındaki.

**e. Aday çıkarımı.** Regex `[A-Z]{2}\d{2}(?:[ \t\r\n]*[\d\w])+` (büyük harf, ignorecase yok). Her aday `clean_iban_candidate` ile temizlenir:
1. OCR harf düzeltmesi: `S/s→5`, `O/o→0`, `I/i/l→1`, `B→8` (tüm string üzerinde).
2. Boşluklar silinir.
3. `TR\d{2}[A-Z0-9]{22}` ile eşleşmeli, ilk 26 karakter alınır, büyük harfe çevrilir, `TR` + 24 rakam olmalı.
Sonra `check_iban_legitimacy`: uzunluk 16–31 ve harf sayısı ≤ 4.

**f. VLM yedeği.** `digital` veya `boxed` eksikse:
- Prompt/şema: kurumsalda `KURUMSAL_PROMPT` + `kurumsal_iban_SCHEMA`, bireyselde `PROMPT` + `iban_SCHEMA` (alanlar `IBAN1`, `IBAN2`, ikisi de `string|null`).
- İçerik: IBAN sayfasının görüntüsü (data URL). Görüntü yoksa o sayfanın markdown metni.
- Çağrı: OpenAI uyumlu (`chat.completions`), model `allianz-vision`, `temperature 0`, `max_tokens 2048`, `response_format: json_schema` (`strict: true`). Mesaj sırası: system, user (içerik), user (prompt).
- Yanıt JSON ayrıştırılır. Bozuksa `{error: json_parsing_failed}`, API hatasında `{error: api_call_failed}` döner (**hata fırlatılmaz**, sessizce yok sayılır).
- `IBAN1` ve `IBAN2`, `fix_ocr_errors` + boşluk silme + `check_iban_legitimacy` ile temizlenir. Yalnız ilgili liste boşsa eklenir. [Dikkat] Burada `clean_iban_candidate`'in katı `TR+24` kuralı **uygulanmaz**, daha gevşek kural geçerli.

**g. Karşılaştırma.** `final_iban2 = boxed[0]`, `digital = digital[0]`.

| digital | boxed | `iban_match` |
|---|---|---|
| var | var | `levenshtein(digital[2:], boxed[2:]) <= distance_threshold` |
| yok | var | `false` |
| var / yok | yok | `null` |

**h. Çıktı.**
```json
{ "output": { "iban_match": true|false|null, "iban2_ai": "TR..."|null } }
```
`debug: true` ise `output.iban1 = digital || ""` eklenir.

**i. Hata eşlemesi.** `ServiceError(status, detail)` → `HTTPException`. Beklenmeyen hata `500 Internal server error`. `SERVICE_DEBUG` açıksa stack trace loglanır.

### 5.2 `/pdf/extract-pages`

- Girdi PDF'ten sayfa aralığı kesilir (`pypdf`). `page_range` boşsa tüm doküman.
- Biçim: `"26"` veya `"2-5"`, 1 tabanlı. Bozuksa (`abc`, `0`, `5-2`) `400`.
- **Anlam:** `pageRange`, çağıranın orijinal dokümandaki sayfa numarasıdır. Çağıran dosyayı zaten kırpıp gönderir. Bu yüzden aralık dosyanın sayfa sayısını aşıyorsa **hata değil**, dosyanın tamamı kullanılır (`92711ab`).
- Yanıt: `{ file (data URL), page_count, source_page_count, page_range }`.

---

## 6. v2 (QR servisi): mantık

`POST /scan-qr` gövde `{ file | base64_data }`.

1. Base64 çözülür (data URL öneki atılır, padding tamamlanır, `validate=False`).
2. Boş ya da geçersizse `400` (`success: false`).
3. Tür `%PDF` baytlarından anlaşılır.
4. **PDF:** her DPI için (`300`, sonra `400`) tüm sayfalar PyMuPDF (`fitz`) ile render edilir. Her sayfada `pyzbar`, olmazsa `zxingcpp` denenir. **İlk bulunan QR metni** döner (sayfa 1'den başlar).
5. **Resim:** `pyzbar` → `zxingcpp` → 4x büyütme → keskinleştir + 4x → gri + eşik(140) + 4x. İlk başarılı olan döner.
6. Yanıt: bulunduysa `{ success: true, data, qr_prompt_text }`. Bulunamadıysa **HTTP 200** `{ success: false, qr_prompt_text: "", error: "QR code could not be read" }`. Bozuk dosya `400`, beklenmeyen hata `500`.

Dikkat: `QR_DECODED_DATA` olarak modele giden metin bu QR'ın ham içeriği.

### 6.1 QR içeriği (test setinden çözüldü)

15 alan, virgülle ayrılmış, 0 tabanlı:

| idx | İçerik |
|---:|---|
| 0 | Form ailesi: `04` Otomatik Katılım, `05` Bireysel Emeklilik |
| 1 | Sözleşme no |
| 3 | `6.2.6.5` (sabit) |
| 4 | Plan/ürün kodu |
| 5 | `istek@allianz.com.tr` |
| 6 | **Sistem IBAN'ı** (boş olabilir) |
| 10 | 28–47 arası sayı (muhtemelen yaş) |
| 11 | `0` ise hakediş yok, boşsa hakediş var |
| 14 | `ALLIANZ` (sabit) |

`idx 11 = 0` yalnız `05` formlarında örneklendi. `04` için hakedişsiz örnek yok.

---

## 7. Karar tablosu: `iban1`

Yeni formda (`iban2` yok) ve hedef akışta uygulanacak kural motoru. VLM yalnız gözlem yapar, karar deterministik.

| Sıra | Senaryo | Koşul | `iban1` |
|---:|---|---|---|
| 1 | 2.1 Hakedişsiz | QR idx 11 = `0`, ya da banka bölümü yok ve "ödeme yapılamayacaktır" | `true` |
| 2 | 1.1 Basılı IBAN dolu | Basılı IBAN geçerli | QR idx 6 |
| 3 | 1.2 Basılı kutu boş | Basılı bölüm var, IBAN yok | `false` |
| 4 | 3.1 Kutucuklu, boş | Paparacard ızgarası var, hücreler boş | `null` |
| 5 | 3.2 Kutucuklu, el yazılı | Izgara dolu, VLM okudu, doğrulandı | okunan IBAN |

Sıra önemli: hakedişsiz kontrolü IBAN varlığından önce gelmeli (`56483448` örneği: QR'da IBAN var ama banka bölümü yok).

3.2'de QR'da sistem IBAN'ı da varsa Levenshtein karşılaştırması (`distance_threshold`) `iban_match`'i üretir. Çelişki durumları (QR'da IBAN var ama sayfada ızgara, ya da tersi) manuele gitmeli, bu kural önerildi, onaylanmadı.

---

## 8. `formType` (V1 / V2)

Çağıranın JSON'a koyduğu alan. Eski/yeni doküman ayrımının ve sınıflandırıcı VLM'in yerini alır. Çalışma varsayımı (**onay bekliyor**):

| `formType` | Çıktı biçimi |
|---|---|
| `V1` (eski) | IBAN matcher biçimi: `iban_match`, `iban2_ai` (+ `iban1` yalnız debug) |
| `V2` (yeni) | `iban1`; `iban2` yok |

Açık: eksik/geçersiz değer, senaryoların hangi dalda geçerli olduğu, `Company` ve `output` biçimi. Detay: `sorular.md` C, `plan.md` 7.5.

QR idx 0 (`04`/`05`) ile `formType` ayrı eksenler.

---

## 9. Yapılandırma

| Ayar | Değer | Kaynak |
|---|---|---|
| `API_BASE_URL` | `http://10.70.6.60:8000/v1` (LiteLLM) | v1 config |
| `MODEL_NAME` | `allianz-vision` | v1 config |
| `API_KEY` | ortam değişkeni | v1 config |
| `OCR_SERVICE_URL` | `http://10.70.6.60:8002/api/v1/extract/text` | v1 config (**[Hedef]** kalkacak) |
| `OCR_TIMEOUT_SECONDS` | `120` | v1 config |
| `PDF_RENDER_DPI` | `300` | v1 config |
| `PDF_RENDER_DPIS` (QR) | `(300, 400)` | v2 config |
| `SERVICE_DEBUG` | `false` | v1 config |
| `distance_threshold` | `2` | istek |
| n8n zaman aşımları | OCR 40 sn, QR 30 sn, structured 40 sn | workflow |

---

## 10. Bilinen sorunlar ve taşırken verilecek kararlar

1. **Sessiz hata yutma.** n8n'de `Extract Pages`, `Predict`, `QR Reader`, `Convert/structured` node'larında `onError: continue`. Hata kaybolur, callback eksik/yanlış gider. Tek serviste her hata sınıflandırılıp (`failReason`) callback'e ya da loga yazılmalı.
2. **OCR adımında hata yutulmuyor.** `OCR Request`'te hata olursa execution düşer, callback gitmez. Tek serviste bu durumda da callback atılmalı mı? [Karar]
3. **`distanceThreshold = 0` imkânsız** (`|| 2`). [Karar]
4. **`iban2_ai` tutarsızlığı:** "sayfa bulunamadı" yolunda `""`, diğer yollarda `null`.
5. **Kurumsal yolda regex `boxed` hiç doldurmuyor**, VLM her seferinde çağrılıyor.
6. **IBAN doğrulama iki farklı kural:** regex yolunda katı (`TR` + 24 rakam), VLM yolunda gevşek (16–31 karakter, ≤4 harf).
7. **`fix_ocr_errors` tüm string üzerinde** çalışır (harf→rakam). `TR` öneki etkilenmez ama IBAN dışı metinde yan etki olur. Yalnız IBAN adayına uygulanmalı.
8. **Fix OCR Encoding etkisiz.** Taşınmaz.
9. **Callback'te yeniden deneme, yetkilendirme, zaman aşımı yok.**
10. **İki zarf:** `Company: "GENAI"` yalnız bireysel akışta. `v2` akışında yok.
11. **Gizli anahtarlar:** `LiteLLM-API-Key` workflow export'larında ve `v1` `docker-compose.yml`'de düz metin. Yeni serviste ortam değişkeni/secret olmalı. Mevcut anahtar rotasyona alınmalı.
12. **Mime tespiti iki yerde** (DetectMime ve `core/files.py`).
13. **OCR servisine bağımlılık.** Prompt ve şemalar (`bireysel_kurumsal_ayrilma`, `_structured`, `bireysel_kurumsal_ayrilma_schema`) OCR servisinde, repoda yok. **[Hedef]** OCR servisi kalkıyor, ama bu metinler elde olmadan alan çıkarımı birebir yeniden yazılamaz.
14. **`ISVEREN_PROMPT` ve `isveren_iban_SCHEMA`** tanımlı ama hiç çağrılmıyor. `SINGLE_IBAN_PROMPT` de kullanılmıyor.
15. **Tek QR:** PDF'te sayfa 1'den başlayıp ilk bulunan QR dönüyor. Kapak sayfasında başka bir QR olursa yanlış QR alınır.
16. **Hata yutma yan etkisi:** VLM hatası (`api_call_failed`) fırlatılmaz, IBAN'sız sonuç `iban_match = null/false` olarak çıkar, hata gibi görünmez.

---

## 11. Hedef: tek Python servisi

Önce davranışı koruyan bir "taşıma" (aşama 1), sonra hexagonal yeniden düzenleme (aşama 2). Aşama 1 için n8n'deki 16 + 7 node'un tamamı bu servisin fonksiyonlarına eşlenir:

| n8n node / servis | Yeni karşılığı |
|---|---|
| `Webhook`, `Edit Fields`, `Respond 202` | Girdi doğrulama + `202` + arka plan görevi |
| `DetectMime`, `If Pdf` | Dosya tespiti (tek yerde) |
| `Extract Pages` | Sayfa aralığı kesme (kırpılmış dosyada toleranslı) |
| `OCR Request`, `Fallback` | **Kalkıyor.** Doğrudan VLM çağrısı |
| `QR Reader Service` | QR çözme (render + okuyucu zinciri) |
| `Prepare LLM Input` | Modele giden girdinin hazırlanması |
| `Convert/structured` | VLM ile alan çıkarımı (şema ile) |
| `Fix Structured Encoding` | Metin düzeltme (gerekirse) |
| `Fix Types` | Çıktı normalizasyonu |
| `/predict` | IBAN kural motoru + gözlem |
| `Edit Fields1`, `If1`, `Callback` | Callback gönderimi |

### 11.1 Hexagonal taslak (aşama 2)

```text
domain/                        (saf Python, I/O yok)
  model/        FormType, QrPayload, IbanCandidate, Scenario, CallbackResult
  services/     iban_validator, iban_matcher (Levenshtein), scenario_decider (7. bölüm),
                qr_parser (15 alan), output_normalizer (Fix Types), text_fixer, page_range
application/
  use_cases/    ProcessSeparationForm   (tek giriş noktası, formType'a göre dal)
  ports/
    in/         ProcessSeparationFormPort
    out/        FileInspector, PdfPageExtractor, PageRenderer, QrDecoder,
                VisionModel, FieldExtractor, CallbackSender, Logger/Clock
adapters/
  in/           fastapi (webhook, health), (ileride kuyruk)
  out/          pypdf, pdf2image/PyMuPDF, pyzbar+zxingcpp, openai_litellm,
                httpx_callback, structlog
```

İlkeler:
- Kural motoru (`iban_validator`, `iban_matcher`, `scenario_decider`, `qr_parser`) saf fonksiyon olacak. Mevcut `v1/tests/test_iban.py` ve 14 test PDF'i doğrulama seti.
- VLM adapter'i yalnız gözlem döndürür, karar domain'de.
- Port sınırlarında hata türleri tipli (`failReason`).

### 11.2 Aşamalar

1. **Karakterizasyon testleri.** 5. ve 6. bölümdeki davranışı (özellikle tablo 5.1.g, 7. bölüm, Fix Types, Fix Structured Encoding) mevcut kodla sabitle. Yeni servis bu testleri geçecek.
2. **Tek servis iskeleti.** Mevcut `v1` ve `v2` kodunu tek pakete topla (çakışan config, mime, hata sınıfları birleştirilir). `v2`'nin QR kodu aynen taşınır (PyMuPDF + pyzbar + zxingcpp).
3. **Giriş/çıkış.** Tek webhook, `formType` dalı, tek callback zarfı, 202 + arka plan.
4. **VLM'e geçiş.** OCR servisi çağrıları kalkar, IBAN gözlemi ve alan çıkarımı doğrudan `allianz-vision`.
5. **Hexagonal ayrıştırma.** Domain/port/adapter ayrımı, bağımlılıkların tersine çevrilmesi.
6. **Doğrulama.** 14 PDF, 2–6 Ekim örneği, eşdeğerlik (özellikle 498 IBAN flag kaydı).
7. **Geçiş.** Gölge mod, sonra n8n workflow'larının kapatılması.

### 11.3 plan.md ile ilişki

`plan.md` bugün QR çözme ve sayfa render'ını n8n Code node'larında (`jsqr`, `mupdf`) çözmeyi öngörüyor. Tek Python servisi bu kararı **değiştirir**: bu iş zaten çalışan Python koduna (`v2`) kalır, n8n'e harici modül izni gerekmez. Bunun onaylanması gerek, ardından `plan.md` güncellenir.

---

## 12. Henüz cevapsız (bu taşımayı engelleyenler)

1. `formType` eşlemesi (V1/V2) ve eksik değer davranışı.
2. DYS çıktı sözleşmesi: `true`/`false`/`null` anlamı, 3.2'deki IBAN alanı, `iban_match` gönderilsin mi, `Company`.
3. Alan çıkarımı için prompt ve şemalar (OCR servisinden alınacak) ve `output` alan listesi.
4. `allianz-vision` PDF'i doğrudan kabul ediyor mu, yoksa sayfa görüntüsü mü gerekli?
5. Servis nerede çalışacak (n8n yerine Docker/Kubernetes?), eşzamanlılık ve kuyruk ihtiyacı (bugün 202 + arka plan).
6. Callback için yeniden deneme ve hata politikası.
