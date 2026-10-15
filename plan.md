# Plan: ayrılma formu IBAN akışının tek workflow'a taşınması

Tarih: 7 Ekim 2026. Bu dosya şimdiye kadar konuştuklarımızın ve kararların tek yerde özeti. Ayrıntılar için:

- `notes.md`: mevcut iki workflow'un ve iki Python servisinin teknik/iş anlatımı, 2–6 Ekim rapor analizi
- `sorular.md`: açık sorular, cevaplananlar, test seti bulguları

Durum: plan taslak. Kod ve workflow değişikliği henüz yapılmadı.

---

## 1. Özet

Bireysel ayrılma akışında OCR'a giren kayıtların %42'si (498/1.185) tek bir adımda, 6. adım IBAN flag'inde, manuele düşüyor. Aynı kayıtlarda TCKN, poliçe no ve yaş adımları geçmiş. Otomasyon oranı %46,5. Bu kapı düzelirse kabaca %88'e çıkması beklenir.

Hedef: `ayrilma-formu-v2` mantığını `Bireysel Kurumsal Ayrılma` workflow'una taşımak, IBAN kararını modelin tahmin ettiği bir flag'den çıkarıp açık kurallara bağlamak, `v1_ibanmatcher` ve `v2` Python servislerini ve OCR servisini (`10.70.6.60:8002`) akıştan çıkarmak.

---

## 2. Problem ve hipotez

**Gözlem (2–6 Ekim bireysel raporu):**

| Neden | Adet | Pay |
|---|---:|---:|
| Otomasyon tamam | 551 | %46,5 |
| 6. adım IBAN flag başarısız | 498 | %42,0 |
| Yaş ve kimlik | 51 + 51 | %8,6 |
| TCKN, meslek, imza, işyeri, vekalet, adres | 34 | %3 |
| OCR'a hiç girmedi (ayrı) | 123 | dosyanın %9,4'ü |

- IBAN flag reddi: QR e-postada %42 (391/930), e-postada %60 (101/168), mektupta %60 (6/10). 390'ı `Manuel = HAYIR`.
- Log 6. adımda flag'in değerini yazmıyor. Kurumsal log: `el yazısı var` otorizasyon, `el yazısı yok` devam.
- Ayrı problem: 123 kayıt `okunabilen bir ATF yok` veya 60 dk timeout ile `Transfer Bekleniyor`'a düşmüş. Çoğu e-posta kanalı ve manuel evet.

**Hipotezler (doğrulanmadı):**

1. Structured çağrı görüntüye bakmıyor. VLM metninden "kutuda el yazısı IBAN var" flag'i basıyor. Basılı IBAN'ı el yazısı sanıyor olabilir.
2. Yeni formda el yazılı IBAN kutusu yok. Şema ve prompt eski form düzeninden kaldıysa flag yeni formda anlamsız ama yine de dolu geliyor.
3. QR'daki IBAN, structured modele `QR_DECODED_DATA` olarak gidiyor. Model bunu kutuda yazılı IBAN gibi okuyor olabilir.

Hipotezleri doğrulamak için 498 kaydın callback `output`'unda IBAN flag'inin ham değerine bakmak ve kaçının `04`/`05`, kaçının e-posta olduğunu çıkarmak gerekiyor.

---

## 3. Alınan kararlar

1. `ayrilma-formu-v2`'nin mantığı `Bireysel Kurumsal Ayrılma` altına taşınacak. Tek workflow, tek callback zarfı.
2. Python servisleri (`v1_ibanmatcher`, `v2` QR) ayağa kaldırılmayacak. Mantık ve log n8n'de kalacak.
3. n8n yöneticisiyle konuşuldu: harici modül ve builtin izni verilebilir. İstenecek modüller Faz 1'de belirlenir (QR için `jsqr`, sayfa render için `mupdf` veya yedeği). Eski "n8n'de ayar açmak zor" kısıtı kalktı.
4. **Eski/yeni doküman ayrımı (`document_type`: `new` / `old`) ve baştaki sınıflandırıcı VLM çağrısı kalktı.** Çağıran, gelen JSON'a `formType` alanını koyacak: `"formType": "V1"` veya `"V2"`. Workflow başındaki bir `If` bu alana göre iki dala ayırır. Sınıflandırma çağrısı yok. Bölüm tespiti (bkz. 5) form içindeki senaryoyu (basılı / kutucuklu / hakedişsiz) ayırmak için duruyor, `formType`'ın yerine geçmiyor.
5. `pageRange` gönderiliyor. Kesilmiş dosyada bu, **orijinal belgedeki sayfa numarası**, kesme talimatı değil. Dosyanın sayfa sayısından büyük bir aralık hata değildir, dosya olduğu gibi kullanılır (`v1_ibanmatcher`'da bu şekilde düzeltildi, `92711ab`). Yeni akışta da aynı davranış. `Hakediş_QR` QR'dan doluyor.
6. İki yol çıktıda ayrılıyor. Yeni formda `iban2` yok, `iban1` var. Hangi `formType` değerinin hangi yola gittiği 7.5'te onay bekliyor. Çalışma varsayımı: V1 = eski form (IBAN matcher çıktısı: `iban_match`, `iban2_ai`), V2 = yeni form (`iban1`, `iban2` yok).
7. **OCR servisi (`8002`) akıştan çıkıyor.** Ayrı bir proje, ek iş yükü. Akışın tamamı doğrudan VLM'e (LiteLLM, `10.70.6.60:8000`) gidecek.

---

## 4. Hedef mimari

```text
Webhook (file, referenceKey, callbackUrl, pageRange, formType: "V1" | "V2")
  -> 202
  -> If formType: V1 dalı / V2 dalı (sınıflandırıcı çağrısı yok)
  -> VLM çağrısı (tek istek, son sayfa/TALEP FORMU)  -> gözlem alanları (JSON)
  -> Kural motoru (Code node, saf JS)               -> iban1 kararı
  -> (opsiyonel) QR çözme                            -> yaş, hakediş, sistem IBAN'ı
  -> Mevcut alan çıkarımı (bireysel/kurumsal şema)
  -> Callback
```

İlke: **VLM gözlem yapar, karar kural motorunda verilir.** 498'in kökü, kararı (flag) modele bırakmaktı.

Bugünkü akışta çıkan/ekleneneler:

| Bugün | Sonra |
|---|---|
| OCR `vlm`, olmazsa `lighton` (`8002`) | Doğrudan LiteLLM HTTP node |
| `convert/structured` (`8002`) | VLM çağrısı veya aynı çağrının parçası |
| `QR Reader Service` (`8006`) | Açık karar (bkz. 7) |
| `Fix OCR Encoding` / `Fix Structured Encoding` | Doğrudan VLM çıktısında bozulma varsa kalır, yoksa kalkar |
| IBAN flag'i modelden | Kural motorundan |
| `Predict`, `Extract Pages` (`8021`) | Kural motoru Code node'u (IBAN doğrulama, Levenshtein) |

---

## 5. Form yapısı ve QR (test setinden)

14 test PDF'i incelendi (`~/Downloads/AI ATF GEÇİSİ TESTLERİ`), 13 benzersiz. Hepsi temiz, dijital üretim, metin katmanı var. El yazısı ve tarama yok.

**Sayfa yapısı:** Sayfa 1 kapak (yalnız görüntü). Ara sayfalar bilgi formu. **Son sayfa `... AYRILMA TALEP FORMU`:** IBAN bölümü ve QR (iki özdeş QR) orada. 5 sayfa = Otomatik Katılım, 6 sayfa = Bireysel Emeklilik.

**QR (virgülle ayrılmış, 15 alan, hepsinde aynı sıra):**

| idx | Anlamı |
|---|---|
| 0 | Form tipi: `04` Otomatik Katılım, `05` Bireysel Emeklilik (doğrulandı) |
| 1 | Sözleşme no |
| 3 | `6.2.6.5` (14/14 sabit) |
| 4 | Plan/ürün kodu gibi (622, 626, 641, 513, 520, 82) |
| 5 | `istek@allianz.com.tr` |
| 6 | Sistem IBAN'ı, boş olabilir. 8/8 basılı formda basılıyla aynı |
| 10 | 28–47 arası sayı, büyük ihtimalle yaş (doğrulanmadı) |
| 11 | `0` = hakedişsiz (4/4), hakedişli formda boş (10/10). Büyük ihtimalle `Hakediş_QR` |
| 14 | `ALLIANZ` |

**Form varyantları ve QR ilişkisi:**

- Basılı IBAN'lı form (`BANKA BİLGİLERİNİZ / IBAN TR…`): QR idx 6 dolu (8/8).
- Kutucuklu form (`IBAN - Paparacard hesabı ile işlem yapılamamaktadır`, boş grid): QR idx 6 boş (2/2). Sistemde IBAN yok.
- Hakedişsiz form: banka bölümü yok, `ödeme yapılamayacaktır` cümlesi var, QR idx 11 = `0`.

**Kritik istisna:** `56483448` hakedişsiz ama QR'da IBAN dolu (`TR82…`), formda banka bölümü yok. "QR'da IBAN varsa döndür" kuralı bu dosyada yanlış sonuç verir. **Hakedişsizlik kontrolü, IBAN doluluğundan önce gelmeli.**

---

## 6. Senaryolar ve kural sırası

| Sıra | Senaryo | Koşul | `iban1` |
|---:|---|---|---|
| 1 | 2.1 Hakedişsiz | `Hakediş_QR = 0` veya banka bölümü yok + `ödeme yapılamayacaktır` | `true` |
| 2 | 1.1 Basılı IBAN dolu | Basılı IBAN geçerli (`TR`+24) | QR idx 6 (QR yoksa açık soru) |
| 3 | 1.2 Basılı kutu boş | Basılı bölüm var, IBAN yok | `false` |
| 4 | 3.1 Kutucuklu, boş | Grid var, hücreler boş | `null` |
| 5 | 3.2 Kutucuklu, el yazılı | Grid var, VLM IBAN okudu, doğrulandı | okunan IBAN (alan adı açık soru) |

Diğer kurallar:

- IBAN doğrulama: `v1/core/iban.py` mantığı JS'e çevrilir: OCR harf düzeltmesi (`S/O/I/l/B` → `5/0/1/1/8`), `TR` + 24 rakam, 26 karakter, en fazla 4 harf kontrolü.
- 3.2'de varsa QR IBAN'ı ile Levenshtein karşılaştırması (`distance_threshold`, varsayılan 2). `v2`'nin `iban_match` mantığı.
- Çelişki (QR'da IBAN var ama sayfada kutucuk, ya da tersi) manuele gitmeli. Bu kural önerildi, onaylanmadı.
- Senaryo 1.2'nin gerçekte oluşup oluşamayacağı belirsiz. Test setinde QR IBAN'ı boş olan her hakedişli form kutucuklu çıkıyor. Sistem IBAN'ı yoksa basılı kutu hiç basılmıyor olabilir.

**Test setindeki karşılığı:**

| Senaryo | Dosyalar |
|---|---|
| 1.1 | 50355396, 50382050, 50382075, 50382077 (iki kez var), 49234917, 49235461, 53641939 |
| 3.1 | 44014608, 44014678 |
| 2.1 | 57261001, 56482881, 56483326, 56483448 |
| 1.2, 3.2 | test setinde yok |

---

## 7. Açık bloke edici konular

**1. Model PDF'i görüyor mu?** `allianz-vision` PDF'i doğrudan kabul ediyorsa akış basit. Etmiyorsa PDF'i görüntüye çevirmek gerekir ve n8n'de hazır yol yok. Hızlı test: aynı test PDF'ini endpoint'e PDF olarak ve JPEG olarak gönder, cevapları karşılaştır. (İç ağdan çalıştırılmalı.)

**2. QR n8n'de çözülebilir mi?** QR servisi gidiyor, VLM QR'ı çözemez. Çözme için sayfa pikselleri lazım. Harici modül izni verilebildiği için ana yol: sayfayı render eden bir kütüphane (`mupdf`) + `jsqr`. Faz 1'de spike ile doğrulanır. Risk: ESM-only paketler (`mupdf` gibi) Code node'da `require` ile yüklenmeyebilir. O durumda yedek: `pdfjs-dist` + `@napi-rs/canvas`. JPEG/PNG girdi için render kütüphanesi görüntüyü açabiliyorsa aynı yol, değilse hafif bir çözücü.

QR çözülmezse kaybedilenler: sistem IBAN'ı ve form tipi basılı metinden okunabilir, hakediş `ödeme yapılamayacaktır` cümlesinden çıkar. **Yaşın başka kaynağı yok.** Rapora göre yaş yalnız 185 bin üstü tutarlarda ret nedeni, 51 kayıt, %4,3. QR'sız çalışmak asıl 498'lik sorunu etkilemez. Bu kabul edilebilirse QR'ı tamamen bırakmak en basit yol.

**3. Çıktı sözleşmesi (DYS'nin beklediği):**

- `true` / `false` / `null` / string hangi sonuca bağlanıyor? Bugünkü 6. adım hangi değerde "Başarısız" diyor?
- 3.2'de dönen IBAN hangi alanda gider (`iban1`, `iban_ai`)? `iban_match` gelir mi?
- JSON'da gerçek boolean/null mı, string mi?
- `Company` alanı iki yolda aynı mı? Bugün `v2` göndermiyor, bireysel `GENAI` gönderiyor.

**4. Mevcut prompt ve şemalar.** `bireysel_kurumsal_ayrilma` (VLM), `bireysel_kurumsal_ayrilma_structured` ve `bireysel_kurumsal_ayrilma_schema` OCR servisinde duruyor. Repoda yok. Alan adlarının (IBAN flag, hakediş, yaş) DYS'nin beklediğiyle birebir kalması gerekiyor. Elinizde varsa workflow'a taşınacak.

**5. `formType` sözleşmesi.** JSON'daki `"formType": "V1" | "V2"` alanı iki dalı belirliyor. Netleşmesi gerekenler:

- V1 ve V2 neye karşılık geliyor? Çalışma varsayımı: V1 eski form (IBAN matcher yolu, `iban_match` + `iban2_ai`), V2 yeni form (`iban1`, `iban2` yok). Doğru mu?
- Senaryo kuralları (bkz. 6: hakedişsiz, basılı, kutucuklu) iki dalda da mı çalışıyor, yoksa belirli bir dalda mı? Örneğin kutucuklu el yazılı IBAN (3.2) yalnız V1'de mi görülüyor?
- Alan eksikse ya da `V1` / `V2` dışında bir değer gelirse ne olsun? Hata mı, varsayılan dal mı, bölüm tespitine düşmek mi? Büyük/küçük harf duyarlılığı (`v2`, `V2`)?
- Alan adı kesin `formType` mı, büyük/küçük harf dahil?
- Her iki dalın çıktı şekli ve `Company` alanı (bkz. 3).
- Dikkat: QR idx 0 (`04` Otomatik Katılım, `05` Bireysel Emeklilik) ürün/form ailesi. `formType` (V1/V2) ile karıştırılmamalı, bunlar ayrı eksenler.

---

## 8. Fazlar

**Faz 0. Teşhis (bağımsız, hemen yapılabilir)**
- 498 kaydın callback `output`'unda IBAN flag'inin ham değeri.
- Bu kayıtların `04`/`05` ve kanal dağılımı.
- Hipotez 3'ü test et: aynı belgeyi QR metnindeki IBAN olmadan ve olarak çalıştır.

**Faz 1. Zemin**
- n8n yöneticisinden modül ve builtin izni (`jsqr`, `mupdf` veya yedeği, gerekirse `pdf-lib`), n8n sürümü ve task runner bilgisi. Spike: 14 test PDF'inin son sayfasını render et, QR'ı çöz.
- `formType` sözleşmesi (7.5): değerler, dal eşlemesi, eksik/geçersiz değer davranışı.
- Model PDF testi (7.1).
- Gerçek belgelerin formatı: PDF / JPEG / PNG / fotoğraf yüzdeleri.
- İş birimine QR/yaş kararı (7.2).
- Çıktı sözleşmesi (7.3).

**Faz 2. Kural motoru (cevaplardan bağımsız başlanabilir)**
- `v1/core/iban.py`, `matcher.py` mantığının JS'e çevrilmesi.
- Birim testleri: `v1/tests/test_iban.py` şartname, 14 test PDF'i entegrasyon girdisi.
- QR ayrıştırıcı: 15 alan, virgül ayrımı, imza kontrolü (idx 3 `6.2.*`, idx 14 `ALLIANZ`), IBAN doğrulama.

**Faz 3. VLM çağrısı**
- LiteLLM HTTP node, `json_schema` çıktısı.
- Önerilen şema (gözlem alanları, karar yok): `form_title`, `bank_section_type` (`printed` / `grid` / `none`), `printed_iban`, `grid_state` (`empty` / `handwritten` / `none`), `grid_iban`, `no_payment_notice` (`ödeme yapılamayacaktır` var mı).
- Kural motoru bu alanlardan senaryoyu seçer (bkz. 6).

**Faz 4. Birleştirme**
- Webhook, 202, `formType` `If`'i (V1 / V2 dalı, sınıflandırıcı VLM çağrısı yok), VLM, kural motoru, alan çıkarımı, callback.
- `formType` eksik veya geçersizse davranış 7.5'teki karara göre. Sessizce varsayılan dala düşmek yerine açık hata ya da loglu varsayılan tercih edilir.
- `ayrilma-formu-v2` workflow'u kapatılır.
- Modele giden QR metninden IBAN çıkarılır (idx 6 boş bırakılır).

**Faz 5. Doğrulama**
- Her `formType` dalı için ayrı test: V1 ve V2 değerleriyle aynı belgeler, eksik `formType`, geçersiz değer (`V3`, `v2`, boş).
- 14 test PDF'i + eksik testler: el yazılı kutucuk (3.2), boş basılı kutu (1.2), basılı IBAN ile QR IBAN'ı farklı form, taranmış/fotoğraflanmış kopya, QR'ı bozuk/olmayan sayfa.
- 2–6 Ekim'den örnek: 498 IBAN flag reddi + 551 otomasyon kaydı. Beklenti: 498'in büyük kısmı 6. adımı geçer, 551 kayıt yine geçer, gerçek el yazısı olanlar hâlâ düşer.
- Gölge mod veya doğrudan geçiş kararı.

**Faz 6. Temizlik**
- `v1_ibanmatcher` ve `v2` klasörlerinin arşivi.
- API anahtarlarının n8n credential'a taşınması. Anahtarlar bugün workflow export'larında ve `v1` `docker-compose.yml`'de düz metin.

---

## 9. Riskler

- IBAN flag'i artık bizim kuralımız. Yanlış yazılırsa gerçek el yazılı IBAN'lı kayıt otomasyonla ödenir. Faz 5'te "gerçek el yazısı hâlâ otorizasyona düşüyor mu" testi zorunlu.
- Test seti temiz ve dijital. Gerçek akıştaki tarama/fotoğraf belgelerde VLM okuması daha kötü olabilir. 3.2 ve 1.2 hiç test edilemiyor.
- Tek VLM çağrısına çok görev yüklemek hatayı büyütür. Gözlem alanları ve kuralların ayrılması bunun içindir.
- QR çözülemezse yaş verisi kaybolur (7.2).
- Callback'e eklenen alan DYS'yi bozabilir.
- Sınıflandırıcı kalktığı için `formType` doğruluğu tamamen çağırana bağlı. Yanlış gönderilen bir değer belgeyi yanlış dala sokar ve bunu yakalayan bir ikinci kontrol yok. Bölüm tespiti ile çelişki (ör. V2 gelmiş ama sayfada kutucuklu IBAN var) loglanmalı, mümkünse manuele gitmeli.
- Dosya adları içerikle uyuşmuyor: `49234917` ("hiç İBANI olmayan") ve `49235461` ("tikli İBANI olmayan") dolu basılı IBAN taşıyor ve QR ile aynı. Test niyeti belirsiz.

---

## 10. Repoda bilinen pürüzler

- Düzeltildi (`faafef5`): `v1_ibanmatcher` importları `iban_matcher.*` diyordu, Dockerfile ve testler `api.*` / `core.*`. Kaynak üst düzey isimlere çevrildi. Canlı deploy paket adıyla (`iban_matcher.api.main:app`) çalışıyorsa bu değişiklik onu bozar, build öncesi kontrol edilmeli.
- `v2/Dockerfile.txt`, `gitignore.txt`, `dockerignore.txt` uzantılı. `docker-compose.yml` `Dockerfile` arıyor.
- `Fix OCR Encoding` structured çağrıdan önce duruyor ve o noktada `output` yok. OCR metnini düzeltmiyor.
- `ISVEREN_PROMPT` yazılmış, hiç çağrılmıyor.
- API anahtarları düz metin (bkz. Faz 6).

---

## 11. Sonraki adım

Önce 7.1 ve 7.2'yi kapat (model PDF testi ve QR kararı). Bunlar mimariyi belirliyor. Cevaplardan bağımsız olarak Faz 0 ve Faz 2 hemen başlanabilir: 498 kaydın ham flag değerine bakmak ve IBAN kural motorunu JS'e çevirip 14 test PDF'iyle denemek.
