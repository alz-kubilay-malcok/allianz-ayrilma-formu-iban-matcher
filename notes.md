# Ayrılma formu — akışlar, iş kuralı, 2–6 Ekim sorunu

Bu not üç parçayı birlikte anlatır: n8n’deki iki workflow, onların çağırdığı iki servis (`v1_ibanmatcher`, `v2`) ve 2–6 Ekim 2026 bireysel OCR raporunun neden otorizasyonda biriktiği.

Kaynaklar:

- `n8n_flows/Bireysel Kurumsal Ayrılma (2).json` — alan çıkarma workflow’u, n8n’de aktif
- `n8n_flows/ayrilma-formu-v2 (2).json` — IBAN eşleştirme workflow’u, n8n’de aktif
- `v1_ibanmatcher/n8n/AYRILMA_FORMU_WORKFLOW.json` — ikinci workflow’un repodaki kopyası
- `n8n_flows/OCR Raporları (Bireysel) - 02.10.2026 - 06.10.2026.xlsx`
- `v1_ibanmatcher/` ve `v2/` servis kodu

Şema adları (`bireysel_kurumsal_ayrilma_schema`) ve 13 adımlık otorizasyon motoru bu repoda yok. Adım metinleri DYS’nin OCR log’undan okundu. Servis URL’leri export’taki iç adreslerdir.

---

## Problem

2–6 Ekim bireysel kuyruğunda OCR belgelerin çoğunu okuyor. Otomasyon yine de %46,5’te kalıyor. Okunan 1.185 kaydın 498’i (%42) tek bir kapıda düşüyor: **6. adım, IBAN flag**.

Bu 498 kayıtta önceki adımlar geçmiş durumda:

1. Vekaletname yok, akış devam.
2. TCKN sistemle eşleşiyor.
3. Poliçe numarası eşleşiyor.
4. Yaş kuralı geçiyor (18 üstü, ya da 18 altı ve 185 bin altı).

Yani sayfa çöp değil, kimlik alanları tutmuş. Akış `6.Adım - IBAN Flag Kontrolü Başarısız -> Otorizasyon` satırında kesiliyor ve imza adımına hiç gelmiyor. 498 kaydın 390’ı `Manuel = HAYIR`: evrak operasyon eliyle içeri alınmış bir tarama değil.

Aynı logun kurumsal satırları bu flag’in anlamını yazıyor:

- `IBAN-Flag = false (el yazısı yok) -> Devam`
- `IBAN-Flag = true (el yazısı var) -> Otorizasyon`

Bireysel 6. adım aynı kapının kısa hali. `Başarısız`, modelin kutuda el yazısı IBAN gördüğü (veya flag’i doldurulmuş saydığı) anlamına geliyor. Bireysel log true/false/null değerini basmıyor; bu yüzden 498’in kaçı gerçek el yazısı, kaçı yanlış alarm, satırdan tek tek sayılamıyor.

Sayıların dağılımı yanlış alarma daha çok benziyor:

| Kanal | 6. adıma gelen | IBAN flag ret | Ret oranı |
|---|---:|---:|---:|
| QR e-posta | 930 | 391 | %42 |
| E-posta | 168 | 101 | %60 |
| Mektup | 10 | 6 | %60 |

QR kanalı dijital formdur. Yine de bu adıma gelen QR kayıtlarının %42’si, TCKN ve poliçe tutmuş halde “el yazısı IBAN” diye manuel kuyruğa iniyor. Ayrı bir **IBAN QR** ret tipi raporda 0. QR servisi (`v2`) bu 498’i kendi adına düşürmüyor. QR metni structured çıkarıma girdi oluyor; kararı veren, el yazısı flag’i.

E-posta ve mektuptaki %60’ın bir kısmı gerçek el yazısıdır. O kısım kural gereği manuel kalmalı: kutuya yazılmış IBAN, sistem IBAN’ından farklı bir hesap talebidir ve insan bakmalıdır.

Bu kapı tek başına otomasyonu belirliyor. 498 IBAN flag reti kalksa, OCR’a girmiş bireysel kayıtlarda otomasyon 551/1.185 (%46,5) seviyesinden yaklaşık 1.049/1.185 (%88) seviyesine çıkar. Kalan %12 yaş, kimlik, TCKN, meslek ve benzeri dağınık retlerdir.

İkinci, daha küçük problem: 1.308 bireysel kaydın 123’ü (%9,4) adım motoruna hiç girmiyor. 120’sinde log `okunabilen bir ATF olmadığı için Transfer Bekleniyor` diyor, 3’ünde OCR 60 dakika içinde dönmüyor. 106’sı e-posta, 107’si `Manuel = EVET`. E-posta ekinde ayrılma talep formu bulunamıyor ya da sayfa form diye sınıflanamıyor.

---

## İki workflow ne iş yapar

İkisi de ayrılma evrakı görür, ikisi de callback’e yazar, ikisinin işi ayrıdır.

| | Bireysel Kurumsal Ayrılma | ayrilma-formu-v2 |
|---|---|---|
| Webhook | `POST /bireysel_kurumsal_ayrilma_IDP_test` | `POST /ayrilma-iban-matcher-v2` |
| İş | Formdaki alanları structured JSON yapmak | İki IBAN’ı çıkarıp birbirine benzetmek |
| Servisler | OCR `10.70.6.60:8002`, QR `10.70.6.60:8006` (`v2`) | IBAN matcher `10.70.6.165:8021` (`v1_ibanmatcher`) |
| Çıktı | Şemadaki tüm alanlar + flag’ler | `iban_match`, `iban2_ai` |
| Excel’deki yeri | 13 adımlık otorizasyon bu çıktıyla çalışır | Kurumsal logda geçen `iban_match` buradan gelir |

Excel’deki “IBAN Flag” satırı birinci workflow’un ürettiği flag’dir. İkinci workflow’un Levenshtein karşılaştırması bireysel 6. adımda görünmüyor. Kurumsal logda `iban_match = False` diye açık geçen 2 satır var; o ifade ikinci servisin dilidir.

---

## İş tarafı

Müşteri sözleşmeden ayrılırken bir form gelir. Para, sistemde kayıtlı IBAN’a ya da formda elle yazılmış başka bir IBAN’a gider. Otomasyonun sorusu şudur: bu evrak, insan bakmadan kapatılabilir mi?

Kapatmak için üst üste şartlar vardır. Biri patlarsa kayıt otorizasyona düşer, istek tipi manuel iptal kuyruğuna (`6.2.6.5-Sözleşme İptal Talebi`) iner. Hepsi geçerse istek tipi `6.2.6.19-Sözleşme İptal Talebi-OCR Otomasyon` olur. Rapordaki istek tipi, gelen evrakın cinsi değil, bu kararın sonucudur: 551 otomasyon kaydı ile 551 adet `6.2.6.19` birebir örtüşüyor. 498 IBAN flag retinin tamamı `6.2.6.5` altında.

### Neden IBAN ayrı bir kapı

Formda iki IBAN yeri vardır:

- **Dijital / sistem IBAN’ı.** Basılıdır. Metin `Sistemde Kayıtlı IBAN no bulunamamıştır` ise bu alan boş sayılır.
- **Kutu IBAN.** Müşterinin elle yazdığı hesaptır. Bireyselde bu kutu “IBAN - Paparacard ile işlem yapılamamaktadır” satırının altındadır. Kurumsalda aynı çift, katılımcı ve işveren bloklarında ayrı ayrı durur (`KATILIMCI IBAN / Hesap no`, `İŞVEREN IBAN / Hesap no`).

İş kuralı: kutu boşsa sistem IBAN’ı kullanılır, akış devam eder. Kutu doluysa müşteri başka hesap istemiştir. O zaman ya IBAN’lar birbirine yeterince yakınsa eşleşme kabul edilir, ya da insan bakar. Kurumsal log bunu “el yazısı var / yok” diye yazar. Bireysel log sadece “IBAN Flag Kontrolü Başarılı / Başarısız” der.

185 bin eşiği kimlik, yaş ve imza kapılarını açar. Tutar altındaysa kimlik kontrolü atlanır (`185K Altı olduğu için kimlik kontrolü yapılmadı`). Üstündeyse yaş boş kalamaz, imza null/false olamaz, kimlik ön-arka ve kimlik TCKN’si aranır.

### Bireysel adımlar (sözleşme iptal)

Logda 5. adım bu üründe basılmıyor; sayaç 4’ten 6’ya atlıyor.

| Adım | Geçerse | Düşerse | 2–6 Ekim |
|---|---|---|---|
| 1. Vekaletname | Yoksa devam | Varsa otorizasyon | 1 ret |
| 2. TCKN | Sistemle aynı | Eşleşmiyor | 13 ret (bireysel özet) |
| 3. Poliçe no | Eşleşiyor | Bu pencerede ret satırı yok | 0 |
| 4. Yaş | 18+ başarılı. 18 altı ve 185 bin altı devam. 18 altı, 185 bin üstü, katkı yapan TCKN yazılmışsa devam | Yaş null ve 185 bin üstü. 18 altı, 185 bin üstü, kimlik yok | 51 “Yaş ve Kimlik” |
| 6. IBAN flag | Başarılı | Başarısız | **498** |
| 7. İmza | Başarılı | null/false ve 185 bin üstü | 4 |
| 8. Ayrılma nedeni | Kod yazılır (görülenler: 46, 48, 49, 51, 52, 53, 54) | Kodun kendisi ret sebebi değil | — |
| 9. Görülme tarihi | Tarih yazılır | — | — |
| 10. Meslek | Flag true veya null, devam | Flag false | 12 |
| 11. İşyeri | Flag true veya null, devam | Flag false | 3 |
| 12. Adres | Flag true veya null, devam | Flag false | 1 |
| 13. Kimlik | 185 bin altıysa atlanır. Üstündeyse ön-arka ve TCKN tutmalı | Kimlik dokümanı yok, ön-arka fail, TCKN uyuşmuyor | 51 “Kimlik” |

Meslek, işyeri ve adres flag’inde polarite IBAN’ın tersidir. `true` veya `null` devam eder; yalnız açık `false` otorizasyondur. Boş flag ret değildir. IBAN’da kurumsal metin tersini söyler: el yazısı **var** (`true`) otorizasyon, **yok** (`false`) devam.

Ayrılma nedeni kodlarının sözlük karşılığı bu repoda yok.

### Kurumsal adımlar (grup / vakıf ibra)

Aynı OCR çıktısı, farklı adım metniyle yürür. 2–6 Ekim detay sayfasında 47 kurumsal satır var; özet sayfalar yalnız bireyseli sayar (1.308).

| Adım | Kural |
|---|---|
| 1 | Vekaletname yoksa devam |
| 2 | Önce vakıf: `Vakıf = 1` değilse veya listede yoksa devam. Sonra TCKN |
| 2b | Grup bilgisi OCR’dan boş gelirse otorizasyon (5 kayıt) |
| 4 | Hakediş oranı ve IBAN flag birlikte. `%100` ve `el yazısı yok` ise devam. `%100` ve `el yazısı var` ise otorizasyon. Ayrı bir satır: iki tarafta da el yazısı yoksa devam |
| 5 | İmza |
| 6 | Ayrılma nedeni (görülenler: 56, 58) veya `Hakediş_QR = 0 -> Devam` |
| 9 | Görülme tarihi |
| 10–12 | Bu örneklerde `Masak = False -> Devam` |
| 13 | 185 bin altıysa kimlik atlanır |

Kurumsal IBAN’da 2 satır şöyle: `IBAN-Katılımcı-Flag = True (el yazısı var), iban_match = False -> Devam`. El yazısı varken eşleşme false ise akış devam etmiş. Bu, “el yazısı varsa her zaman otorizasyon” cümlesinin istisnasıdır ve örnek sayısı 2’dir. İşveren tarafında el yazısı var olan 2 satır istisnasız otorizasyona gitmiş.

### Flag sözlüğü (log + workflow’dan)

Structured çıktıda boolean flag’ler bilinçli olarak string’e çevrilmez. Workflow yalnız üç alanı string yapar: `Hakediş Oran - Katılımcı`, `Hakediş Oran - İşveren`, `Kimlik kartından TCKN`. Sayı gelirse `"100"` gibi düz string olur; `100.0` yüzünden kural kaçar diye.

Logda adı geçen diğer alanlar: vekaletname, TCKN, poliçe, yaş, IBAN flag, imza, ayrılma nedeni, görülme tarihi, meslek, işyeri, adres, masak, vakıf, grup bilgisi, kimlik ön/arka, kimlikten TCKN, hakediş oranı, `Hakediş_QR`, kurumsalda `iban_match`.

---

## Workflow 1 — Bireysel Kurumsal Ayrılma

Amaç: base64 evrakı al, OCR + QR ile oku, structured şemaya dök, sonucu callback’e bırak. 13 adımlık kararı bu workflow vermez. Kararı DYS, bu JSON’a bakarak verir.

### Girdi

```text
POST /bireysel_kurumsal_ayrilma_IDP_test
{
  "file": "<base64 veya data-URL>",
  "referenceKey": "...",
  "callbackUrl": "..."
}
```

Alan kökte de gelebilir, `body` altında da. Webhook cevabı hemen **202**:

```json
{ "status": "processing", "message": "Request accepted" }
```

OCR dakikalar sürebilir. Çağıran taraf sonucu callback’ten bekler.

### Akış

```text
Webhook
  -> Edit Fields          file, referenceKey, callbackUrl
  -> Respond to Webhook   202, bağlantı kapanır
  -> OCR Request          vlm, prompt bireysel_kurumsal_ayrilma
  -> If                   status=success VE text dolu
       evet -> QR Reader
       hayır -> Fallback OCR (lighton, aynı prompt) -> QR Reader
  -> Prepare LLM Input
  -> Fix OCR Encoding
  -> Convert/structured
  -> Fix Structured Encoding
  -> Fix Types
  -> Edit Fields1         output, Company=GENAI, ReferenceKey, callbackUrl
  -> If1                  callbackUrl dolu mu
       evet -> HTTP Request1   callback’e POST
       hayır -> Edit Fields2   referenceKey, Company, output (webhook cevabı zaten gitmiş olur)
```

### OCR

`POST http://10.70.6.60:8002/api/v1/extract/text`

```json
{
  "file": "<Edit Fields.file>",
  "ocr_tool": "vlm",
  "promptName": "bireysel_kurumsal_ayrilma"
}
```

Başarı: `status == success` ve `text` boş değil. Değilse aynı URL, `ocr_tool: lighton`. Prompt adı değişmez. Prompt metni OCR servisindedir, bu repoda yoktur.

Dönen `text` iki parçalı kullanılır. Ayraç satırı `FULL_TEXT_OCR:` dir.

- Ayraçtan öncesi: `vlm_text` (modelin yorumu / alan taslağı)
- Ayraçtan sonrası: `raw_ocr_text` (ham metin)

Ayraç yoksa `vlm_text` tüm metin olur, `raw_ocr_text` boş kalır.

### QR

`POST http://10.70.6.60:8006/scan-qr` — bu `v2` servisidir.

```json
{ "base64_data": "<Edit Fields.file>" }
```

Cevaptan sırayla ilk dolu alan alınır: `qr_prompt_text`, `qr_data`, `data`, `result`, `text`. QR okunamazsa bu alan boş string olur ve structured çağrı QR’sız devam eder. Workflow QR hatasında durmaz.

`v2` ne yapar:

- Girdi `file` veya `base64_data`. Data-URL önekini atar.
- İlk 4 bayt `%PDF` ise PDF, değilse görüntü.
- PDF: her sayfa önce 300 DPI, olmazsa 400 DPI raster. Her sayfada pyzbar, sonra zxing. İlk QR’da durur.
- Tek görüntüde bu yetmezse 4 kat büyütme, keskinleştirip büyütme, eşikleyip büyütme.
- Başarı: `{ success: true, data, qr_prompt_text }` ikisi de aynı metin.
- QR yok: HTTP 200, `success: false`, `error: "QR code could not be read"`.
- Bozuk base64 veya bozuk görüntü: 400. Beklenmeyen hata: 500.

Port 8006. `docker-compose.yml` imajı `Dockerfile` adıyla arar; repoda dosya `Dockerfile.txt` diye durur.

### Structured çıkarım

`POST http://10.70.6.60:8002/api/v1/convert/structured`

Gövde alanları:

- `text`: üç blok birleşik

```text
VLM_OUTPUT:
<vlm_text>

QR_DECODED_DATA:
<qr_data>

FULL_TEXT_OCR:
<raw_ocr_text>
```

- `schemaName`: `bireysel_kurumsal_ayrilma_schema`
- `text_mode`: `allianz-text`
- `promptName`: `bireysel_kurumsal_ayrilma_structured`

Şema ve prompt OCR servisindedir. Cevap `structured_data.output` altında düz key-value gelir. Sonraki node bunu `output`’a taşır.

### Türkçe karakter tamiri

OCR bazı Türkçe harfleri başka Unicode kodlarına bozar. İki code node aynı haritayı uygular (`İ Ş Ü Ğ ı ü ö ç ş ğ Ö Ç Â` ve bir ek set). Değiştirme hem anahtara hem string değere yapılır.

Sıra önemli: `Fix OCR Encoding`, structured çağrıdan **önce** duruyor ve yalnız `output` objesini gezdiriyor. O noktada `output` daha yok; `vlm_text` / `raw_ocr_text` tamir edilmeden structured’a gider. Asıl tamir `Fix Structured Encoding` içindedir, çağrıdan sonra. İlk node bugün OCR metnini düzeltmez.

### Callback

`callbackUrl` doluysa:

```json
{
  "referenceKey": "<gelen key>",
  "output": { },
  "Company": "GENAI"
}
```

Boşsa callback atlanır, sonuç workflow item’ında kalır. Webhook cevabı bu sırada çoktan 202 dönmüştür.

---

## Workflow 2 — ayrilma-formu-v2

Amaç: evraktan iki IBAN çıkar, yakın mı bak, sonucu callback’e yaz. Alan şeması, QR, yaş, imza bu akışta yoktur.

Repodaki `v1_ibanmatcher/n8n/AYRILMA_FORMU_WORKFLOW.json` aynı işin `AYRILMA-FORMU-ASYNC-VLM-V2` kopyasıdır. Export farkı: o kopyada webhook `responseMode: onReceived` ve gövde `status: processing`. `n8n_flows` export’unda `responseMode` alanı boş, `options.responseData` aynı kabul gövdesini taşır.

### Girdi

```text
POST /ayrilma-iban-matcher-v2
{
  "file": "<base64 veya data-URL>",
  "referenceKey": "...",
  "callbackUrl": "...",
  "distanceThreshold": 2,
  "debug": false,
  "pageRange": ""
}
```

`distanceThreshold` yoksa 2. `debug` yoksa false. `pageRange` yoksa boş: PDF kesme “tüm sayfalar” demektir. 22 Eylül webhook testinde bir JPEG için `iban_match: true` dönmüş.

### Akış

```text
Webhook
  -> Edit Fields
  -> DetectMime          magic byte ile pdf / jpeg / png
  -> If Pdf
       pdf  -> Extract Pages (8021) -> Predict
       değil -> Predict
  -> Callback            her zaman, Edit Fields.callbackUrl
```

DetectMime, data-URL başlığından çok base64 önekine bakar: `JVBERi` pdf, `/9j/` jpeg, `iVBORw0KGgo` png. Dosyayı `data:<mime>;base64,...` haline getirir.

### Sayfa kesme

Yalnız PDF. `POST http://10.70.6.165:8021/pdf/extract-pages`

```json
{
  "file": "<data-URL>",
  "page_range": "<pageRange>",
  "reference_key": "<referenceKey>"
}
```

`page_range` 1 indeksli, `3` veya `2-4`. Boşsa tüm sayfalar. Aralık PDF’in dışına taşarsa 400. Cevap kesilmiş PDF’in data-URL’i, `page_count`, `source_page_count`. Predict bu kesilmiş dosyayı alır. Görüntü bu node’a girmez.

### Predict

`POST http://10.70.6.165:8021/predict`

```json
{
  "reference_key": "...",
  "file_base64": "<data-URL>",
  "distance_threshold": 2,
  "debug": false
}
```

Cevap:

```json
{
  "output": {
    "iban_match": true,
    "iban2_ai": "TR....",
    "iban1": "TR...."
  }
}
```

`iban1` yalnız `debug: true` iken gelir. `iban2_ai` kutu IBAN’dır. Eşleşme yoksa `iban_match` `false` veya `null` olabilir (aşağıdaki tablo).

Callback:

```json
{
  "referenceKey": "...",
  "output": { }
}
```

Predict hata gövdesi dönerse `output` yerine `{ "error": "<detail|message|request_failed>" }` gider.

---

## v1_ibanmatcher — predict mantığı

Port 8021. OCR’ı kendisi çağırır, QR çağırmaz. Vision modele yalnız regex yetmezse düşer.

### 1. Dosya

PDF, JPEG, PNG. PDF ise her sayfa görüntüye çevrilir ve sayfa sayfa OCR’a gider (`ocr_tool: lighton`, prompt adı yok). Görüntü tek çağrıdır. OCR URL varsayılanı `http://10.70.6.60:8002/api/v1/extract/text`.

### 2. İlgili sayfa

Sayfa metninde `IBAN`, `paparacard` veya `Banka Bilgileriniz` aranır. Hiç yoksa:

```json
{ "output": { "iban_match": false, "iban2_ai": "" } }
```

### 3. Kurumsal mı, bireysel mi

Sayfada `KATILIMCI ... VEREN BANKA BILGILERI` bloğu varsa kurumsal. Bu bloktaki IBAN adayları dijital listeye yazılır. Kutu listesi regex ile dolmaz; vision’a kalır.

Bireyselde:

- `papara` kelimesine kadar olan kısım dijital IBAN (ilk geçerli aday).
- `papara ... nakit ihtiyacı` arası kutu IBAN (ilk geçerli aday).

Aday `TR` + 24 haneli, toplam 26 karakter olmalı. OCR harf karışıklığı düzeltilir: `S/O/I/l/B` -> `5/0/1/1/8`. Bu düzeltme IBAN’ın harf içermemesi varsayımına dayanır; TR’den sonrası rakam olmalıdır. 16–31 uzunluk ve en fazla 4 harf “meşru” sayılır, asıl kabul TR26’dır.

### 4. Vision yedek

Dijital veya kutu listesinden biri boşsa vision (`allianz-vision`, OpenAI uyumlu API) devreye girer. Girdi, ilgili sayfanın görüntüsüdür; görüntü yoksa o sayfanın markdown’ı.

- Bireysel prompt: birinci IBAN `IBAN:` sonrası dijital. `Sistemde Kayıtlı IBAN no bulunamamıştır` ise null. İkinci IBAN yalnız `IBAN - Paparacard ile işlem yapılamamaktadır` altındaki kutudan.
- Kurumsal prompt: ikisi de `KATILIMCI BANKA BILGILERI` içinde, `KATILIMCI IBAN / Hesap no` sonrası. İşveren bloğundan IBAN alınması yasak.

Kodda `ISVEREN_PROMPT` de yazılıdır. Matcher onu çağırmaz. İşveren IBAN’ı bu servisten çıkmaz.

Vision sonucu da aynı temizlik ve meşruiyetten geçer. Regex’in bulduğu liste vision ile ezilmez; vision yalnız boş listeyi doldurur.

### 5. Karşılaştırma

İki IBAN’ın ilk iki karakteri (`TR`) atılır, kalan 24 hane Levenshtein mesafesine girer. Mesafe `distance_threshold` (varsayılan 2) ise `iban_match: true`.

| Dijital | Kutu | iban_match |
|---|---|---|
| var | var, mesafe ≤ eşik | true |
| var | var, mesafe > eşik | false |
| yok | var | false |
| var | yok | null |
| yok | yok | null |

`null`, “karşılaştırılamadı” demektir. `false`, “kutu var, sistem IBAN’ı ile tutmuyor ya da sistem IBAN’ı yok” demektir. Kurumsal logdaki `iban_match = False -> Devam` satırı bu false değerine bakıyor.

### Bu servisin 498 ile ilişkisi

Bireysel 6. adım `iban_match` demiyor, `IBAN Flag` diyor. IBAN QR ret kovası 0. 498 kaydın açıklaması bu servisin mesafe hesabı değil, birinci workflow’un structured flag’idir. İkinci servis kurumsal hakediş kuralında ve bilinçli bir IBAN eşleştirme çağrısında devreye girer.

---

## 2–6 Ekim sayıları

Dosya adı bireysel. Detay sayfasında 1.355 satır var: 1.308 bireysel + 47 kurumsal. Özet sayfalar 1.308’i kullanır.

OCR’a giren bireysel: 1.185 (%90,6). Girmeyen: 123 (%9,4).

Otorizasyon kırılımı, OCR’a girenlerin içinde:

| Kontrol | Adet | Oran | Logdaki cümle |
|---|---:|---:|---|
| Otomasyon | 551 | %46,5 | Adımlar otorizasyonsuz bitmiş |
| IBAN Flag | 498 | %42,0 | 6. adım IBAN flag başarısız |
| Yaş ve Kimlik | 51 | %4,3 | Yaş null + 185 bin üstü (37), 18 altı + 185 bin üstü + kimlik yok (10), 18 altı + 185 bin üstü (4) |
| Kimlik | 51 | %4,3 | Kimlik dokümanı yok, ön-arka fail, TCKN uyuşmuyor |
| TCKN | 13 | %1,1 | 2. adım eşleşmiyor |
| Meslek | 12 | %1,0 | Meslek flag false |
| İmza | 4 | %0,3 | İmza null/false, 185 bin üstü |
| İşyeri | 3 | %0,25 | İşyeri flag false |
| Vekaletname | 1 | | Vekaletname var |
| Adres | 1 | | Adres flag false |
| Sözleşme no, IBAN QR, Masak | 0 | | Bu pencerede ret yok |

Kanal, tüm 1.355 satır: QR e-posta 1.008, e-posta 334, mektup 10, SMS eksik evrak 3. Havuz neredeyse tamamen DYS INDEX (1.311).

123 girmeyenin 120’si ATF okunamadı, 3’ü timeout. ATF’nin 106’sı e-posta, 107’si manuel evet. QR e-postada da 16 ATF vardır; o kanalda formun kendisi beklendiği için bu 16 ayrı bakılmalı.

Yaş-null retlerinin 34/37’si e-posta. Taranmış formda yaş kutusu boş dönmüş, tutar 185 binin üstünde olduğu için kural geçirmiyor.

---

## Ne bozuk, ne sağlam

Sağlam olan: evrakın okunması. 498 IBAN retinde TCKN ve poliçe tutuyor. Vekalet, sözleşme no ve Masak bu pencerede neredeyse hiç ret üretmiyor. QR servisi ayrı bir ret kovası doldurmuyor.

Bozuk olan kapı: bireysel IBAN el yazısı flag’i. Structured model, QR formdaki basılı veya kutu içindeki IBAN’ı el yazısı diye işaretliyor. Düz e-posta ve mektupta oran daha yüksek (%60); orada gerçek el yazısı ile model hatası karışık.

İkinci delik: manuel e-posta eklerinde ATF sınıflandırması. %9,4 hiç başlamadan Transfer Bekleniyor’a gidiyor.

Bakılacak yer şema ve `bireysel_kurumsal_ayrilma_structured` prompt’udur. İkisi de OCR servisinde, bu repoda değil. 6. adımın beklediği alanın adı, true/false polaritesi ve QR metninin o flag’e nasıl bağlandığı orada yazılıdır. Log bu değeri basmadığı için bir sonraki teşhis, 498 kayıtta callback `output` içindeki IBAN flag ham değerine bakmaktır.

---

## Repodaki teknik pürüzler

Bunlar Ekim retlerinin nedeni değil. Servisi ayağa kaldırırken sürtünür.

- `v1_ibanmatcher` importları `iban_matcher.api` / `iban_matcher.core` der. Dockerfile `api/` ve `core/` kopyalar, `uvicorn api.main:app` çalıştırır. Testler `from core...` / `from api.main` der. Paket adı ile dizin adı uyuşmuyor.
- `v2` imaj dosyası `Dockerfile.txt`. Compose `Dockerfile` arar.
- `Fix OCR Encoding` structured’dan önce durur ve `output` olmayan item’ı gezdirir. Türkçe tamir pratikte sonraki node’da olur.
- `ISVEREN_PROMPT` matcher tarafından çağrılmaz.
- Workflow export’larında ve `v1` compose dosyasında API anahtarı düz metin durur. Notun içine yazılmadı; repoda durmaları ayrı bir iş.
