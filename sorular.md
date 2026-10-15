# Açık sorular ve netleşmesi gereken yerler

Bağlam: `ayrilma-formu-v2` mantığı `Bireysel Kurumsal Ayrılma` workflow'u altına taşınacak. `v1_ibanmatcher` ve `v2` Python servisleri ayağa kaldırılmayacak. n8n'de ayar açıp kapatmak (ör. harici modül izni) zor. Girişte `formType: V1 | V2` olacak. Sınıflandırıcı VLM yok.

Durum işaretleri: `[ ]` açık, `[x]` cevaplandı.

---

## A. Zaten cevaplananlar (referans)

- [x] `pageRange` gönderiliyor. Sayfa kesme ihtiyacı sürüyor.
- [x] QR'dan `Hakediş_QR` gibi alanlar doluyor. QR okuma atlanamaz.
- [x] Callback `output` iki yolda farklı olacak. Yeni formda `iban2` yok, yalnız `iban1` var.
- [x] n8n'de modül veya env ayarı açmak zor. Workaround gerekiyor.
- [x] Yeni formda el yazılı IBAN kutusu yok.

---

## B. VLM'e doğrudan gitmek (OCR servisi `8002` akıştan çıkıyor)

**Karar:** OCR servisi ayrı bir proje, ona bağımlılık ek iş yükü. Şimdilik akışın tamamı n8n'den doğrudan VLM'e (LiteLLM, OpenAI uyumlu) gidecek. Eski B.1–B.7 sorularının çoğu bu kararla düştü. `promptName`, `page_range`, sayfa metni ayracı ve servisin QR desteği artık konu değil.

Yeni durumda VLM çağrısı n8n'de bir HTTP node, prompt ve şema workflow içinde yaşıyor. Bunların hepsi artık bu repoda yazılı olmalı.

Bunun sorduğu yeni sorular:

1. [ ] **PDF'i VLM nasıl görecek?** `allianz-vision` modeli (LiteLLM, `10.70.6.60:8000`) PDF'i doğrudan kabul ediyor mu (`file` içerik tipi veya `data:application/pdf`)? Etmiyorsa PDF'i görüntüye çevirmek gerekiyor ve n8n'de bunun hazır bir yolu yok. Bu tek soru bütün akışı belirliyor. Hızlı test: tek bir test PDF'ini endpoint'e PDF olarak ve JPEG olarak gönderip cevabı karşılaştırmak.
2. [ ] Model aynı anda kaç sayfa/görüntü kabul ediyor, bağlam ve süre sınırı nedir? Test PDF'leri 5–6 sayfa. Gerekirse yalnız son sayfa (TALEP FORMU) gönderilir.
3. [ ] Bu modelle yapılandırılmış çıktı (`json_schema`, `strict`) çalışıyor mu? `v1` `vlm.py` bunu kullanıyordu.
4. [ ] Bugünkü `bireysel_kurumsal_ayrilma` (VLM) ve `bireysel_kurumsal_ayrilma_structured` prompt'larının ve `bireysel_kurumsal_ayrilma_schema` şemasının metni elde var mı? OCR servisi kalkınca bunları workflow'a taşımak gerekecek. Alan adları (özellikle IBAN flag, hakediş, yaş) DYS'nin beklediğiyle birebir aynı kalmalı.
5. [ ] OCR servisinin iki aşamalı yapısı (önce `vlm`, olmazsa `lighton` yedeği, sonra `convert/structured`) tek bir VLM çağrısına iner mi, yoksa iki çağrı (okuma + yapılandırma) korunacak mı? Tek çağrı daha ucuz ve hızlı, ama prompt büyür.
6. [ ] OCR servisi sayfa metnine `FULL_TEXT_OCR:` ayracıyla ham metin ekliyordu ve structured adım bunu kullanıyordu. VLM-only akışta ham metin gerekli mi, yoksa görüntüden doğrudan alanlar mı çıkarılacak?
7. [ ] Türkçe karakter bozulması (`Fix OCR Encoding`, `Fix Structured Encoding`) OCR servisinin çıktısına özgüydü. Doğrudan VLM çıktısında bu bozulma oluşuyor mu? Oluşmuyorsa bu iki node kalkar.

**QR için bu karar ne anlama geliyor:** QR servisi (`v2`, port 8006) da ayağa kalkmıyor. VLM görüntüden QR'ı çözemez. `Hakediş_QR` ve yaş (büyük ihtimalle idx 10) QR'dan geliyor. QR'ın n8n içinde çözülebilmesi için sayfa görüntüsü piksellerine erişim şart. Bkz. D bölümü, yeni D.0.

---

## C. `formType` ve yönlendirme

Karar: `document_type` (`new` / `old`) ve baştaki sınıflandırıcı VLM kalktı. Çağıran JSON'a `"formType": "V1"` veya `"V2"` koyacak. Bu belgenin diğer bölümlerinde geçen `new` / `old` ifadeleri `formType` dalları olarak okunmalı (çalışma varsayımı: V1 = eski, V2 = yeni).

1. [ ] V1 ve V2 neye karşılık geliyor? V1 = eski form (IBAN matcher yolu), V2 = yeni form (`iban1`, `iban2` yok) varsayımı doğru mu?
2. [ ] Senaryolar (hakedişsiz, basılı, kutucuklu boş, kutucuklu el yazılı) iki dalda da mı geçerli, yoksa belirli bir dala mı ait?
3. [ ] `formType` eksikse, boşsa veya `V1` / `V2` dışındaysa ne olsun? Hata mı, varsayılan dal mı? `v2` gibi küçük harf kabul edilsin mi?
4. [ ] Alan adı kesin `formType` mı (büyük/küçük harf)? Webhook gövdesinde mi, başka bir yerde mi gelecek?
5. [ ] `formType` ile sayfadaki içerik çelişirse (ör. V2 gelmiş ama sayfada kutucuklu IBAN var) manuele mi gitsin, yalnız loglansın mı?
6. [ ] Bu alan ne zamandan itibaren gönderilecek? Geçiş döneminde alan olmayan istekler gelebilir mi?

---

## D. QR okuma

n8n Code node'da harici modül yok. Hakediş buradan doluyor. OCR servisi ve QR servisi (`v2`) akıştan çıkıyor. Bu yüzden eski D.5'teki "OCR servisi QR'ı döndürsün" seçeneği düştü.

**D.0 (yeni, bloke edici).** n8n içinde QR'ı çözmek için sayfa görüntüsüne ihtiyaç var, hem `jsQR` hem başka her yöntem için. Üç yol var:

1. **Dosya zaten görüntü** (e-postadan JPEG/PNG gelirse): `jsQR` + bir JPEG/PNG çözücü Code node'a yapıştırılır. Harici modül ve ayar gerekmez, ama kod büyük (yüzlerce KB).
2. **PDF içinde taranmış görüntü** (`/DCTDecode` sayfa görüntüsü): görüntü akışı PDF baytlarından çıkarılır, aynı yolla çözülür. Kırılgan, tarayıcıya göre değişir.
3. **PDF dijital üretim** (test setindeki gibi): QR gömülü ayrı bir resim olabilir. Çıkarılabilir ama sıkıştırma (`/FlateDecode`) için `zlib` gerekir ve Code node'da `require` kapalıysa çalışmaz.

Hiçbiri temiz değil. Seçenek dışı: VLM'in QR'ı "okuması". Metni yanlış veya uydurma döndürür, doğrulanamaz.

Eğer QR çözülemezse neyin kaybolduğu: `iban1` (sistem IBAN'ı), form tipi (`04`/`05`), hakediş (idx 11) ve yaş (idx 10, tahmin). IBAN ve form tipi basılı metinden okunabilir. Yaşın başka kaynağı yok. Rapora göre yaş yalnız 185 bin üstü tutarlarda ret nedeni (37+10+4 = 51 kayıt, %4,3).

1. [ ] QR'ı çözmeden devam edilebilir mi? Yani `iban1` basılı IBAN'dan, hakediş "ödeme yapılamayacaktır" cümlesinden, yaş boş kalarak? Kaybedilen yaş sinyali iş birimi için kabul edilebilir mi?
2. [ ] Gerçek akışta belge nasıl geliyor? PDF mi, e-posta eki olarak JPEG/PNG mi, fotoğraf mı? Yüzdeleri varsa bilmek, D.0'daki yolu seçmek için gerekli.
3. [ ] QR çözme için Python servisini ayrı bir bileşen olarak tutmak, ama OCR'dan bağımsız (küçük, tek amaçlı), mümkün mü? "Ayağa kaldıramıyoruz" kısıtının tam kapsamı ne: sunucu mu yok, onay mı yok?

1. [ ] QR sadece formun içinde mi geliyor, yoksa e-posta gövdesinde veya ekte ayrı da olabilir mi?
2. [ ] QR PDF içinde vektör mü, gömülü resim mi? (Gömülü resim ise çıkarmak daha kolay.)
3. [ ] Bugün `v2` hangi alanları besliyor? `Hakediş_QR` dışında QR'dan dolan başka alan var mı?
4. [ ] QR metni structured çağrıda sadece ipucu mu, yoksa bazı alanlar yalnız QR'dan mı geliyor? (QR okunamazsa o alanlar boş mu kalıyor?)
5. [ ] QR çözümü için hangisi kabul: OCR servisi QR'ı döndürsün (önerilen), `jsQR`'ı Code node'a yapıştıralım (resimde işe yarar, PDF'te yetmez), VLM QR'ı okusun (riskli)?

### D2. QR çıktı biçimi (örnek geldi)

Örnek satır: virgülle ayrılmış, 15 alan, sıralı.

```text
04,50355396,,6.2.6.5,622,istek@allianz.com.tr,TR73........4070,,,,29,,,,ALLIANZ
```

Okuma tahmini: 1 belirsiz, 2 poliçe/sözleşme no, 4 istek tipi kodu, 5 belirsiz, 6 e-posta, 7 sistem IBAN'ı, 11 belirsiz, 15 şirket.

1. [ ] Alanların tam sözlüğü var mı? Özellikle 1, 5 ve 11 ne anlama geliyor?
2. [ ] `Hakediş_QR` bu satırın hangi alanı? (Alan 11 `29` mu, başka bir şey mi?)
3. [x] Alan sayısı ve sırası sabit mi? Test setindeki 14 PDF'in hepsinde 15 alan, aynı sıra. idx 0 form tipi (`04` = Otomatik Katılım, `05` = Bireysel Emeklilik, form başlığıyla doğrulandı). idx 4 plan/ürün kodu gibi (622/626/641 ve 513/520/82). Sürüm farkı alan sırasını değiştirmiyor.
4. [x] idx 6 sistem IBAN'ı mı? Evet, 8/8 basılı IBAN'lı formda QR IBAN'ı basılıyla aynı. Sistemde IBAN yoksa alan boş geliyor ve form kutucuklu (Paparacard) çıkıyor (2/2). Ama hakedişsiz bir formda da QR'da IBAN olabilir (`56483448`), form o IBAN'ı basmıyor.
   - idx 11 = `0` olanlar tam olarak 4 hakedişsiz form, 10 hakedişli formda boş. Büyük ihtimalle `Hakediş_QR`. Küçük örnek, doğrulanmalı.
   - idx 10 değerleri 28–47. Muhtemelen yaş (log'daki `YAŞ Alanı Null` e-posta kanalında çıkıyor, çünkü QR yok). Doğrulanmalı.
5. [ ] `iban1` için QR'ın 7. alanını birincil kaynak yapalım mı, OCR regex'i sadece yedek mi olsun? Çelişirse hangisi geçerli?
6. [ ] 4. alan (`6.2.6.5`) istek tipi kodu. Bu alan yönlendirmede veya `formType` kararında kullanılabilir mi?
7. [ ] QR içindeki IBAN, structured modele `QR_DECODED_DATA` olarak gidiyor. Bu IBAN'ın modelin "kutuda el yazısı IBAN var" kararını etkileyip etkilemediğini test edelim: aynı belgeyi QR metni olmadan ve olarak çalıştırıp flag'e bakalım.
8. [ ] QR içeriği kişisel veri taşıyor (e-posta, IBAN, poliçe no). Loga ve test dosyalarına maskeli mi yazılacak?

---

## E. IBAN flag ve DYS kuralı

1. [ ] 6. adım, `new` formda hangi değerle geçer? Alan `false` mu gelsin, hiç gelmesin mi, `null` mu?
2. [ ] DYS 6. adımı hangi alan adıyla okuyor? Structured çıktıdaki tam anahtar adı nedir?
3. [ ] Bireysel log "IBAN Flag Kontrolü Başarısız" diyor ama true/false basmıyor. DYS tarafında bu mesaj hangi koşulla üretiliyor? Alan yoksa mı, `true` ise mi, `null` ise mi?
4. [ ] 2–6 Ekim'deki 498 kaydın callback `output`'unda IBAN flag'inin ham değeri nedir? (Hipotezi doğrular: ya `true`, ya `null`/eksik.)
5. [ ] 498 kaydın kaçı `new`, kaçı `old` form? Kanal (QR e-posta / e-posta) formun tipini belirler mi?
6. [ ] `old` formda kutu IBAN'ı dolu ve sistem IBAN'ı ile eşleşiyorsa kayıt otomasyonda kalsın mı, yoksa kutu dolu olması tek başına manuel sebebi mi?
7. [ ] Kurumsal logda 2 satır `IBAN-Katılımcı-Flag = True (el yazısı var), iban_match = False -> Devam` diyor. El yazısı varken eşleşme false ise devam etmesi kasıtlı mı?
8. [ ] `old` formda Levenshtein eşiği 2 doğru mu? Eşiğin iş tarafında bir karşılığı var mı?

---

## F. Callback ve çıktı sözleşmesi

1. [ ] Zarf aynı mı kalacak? `referenceKey`, `output`, `Company` ortak mı?
2. [ ] `ayrilma-formu-v2` callback'inde `Company` yok, bireysel akışta `GENAI` var. Tek akışta hangisi?
3. [ ] `old` yolu çıktısı: `iban_match`, `iban2_ai`. `iban1` yalnız `debug` iken mi gelecek, hep mi?
4. [ ] `new` yolu çıktısı: `iban1` olacak, `iban2` hiç yok. `iban_match` alanı bu yolda gönderilecek mi, yoksa hiç mi?
5. [ ] `output` içine ek alan eklemek (ör. `formType`, `route`) DYS'yi bozar mı? Bozmuyorsa hangi tipi (`new`/`old`) çalıştığını görmek için işe yarar.
6. [ ] Hata durumunda `old` yolu `{ error: ... }` dönüyor. `new` yolunda hata gövdesi ne olacak? Hata için ortak biçim var mı?
7. [ ] `callbackUrl` boşsa mevcut davranış: callback atlanıyor, 202 çoktan dönmüş. Bu aynen kalacak mı?

---

## G. Page range

1. [ ] `pageRange` hangi formatta geliyor? `3`, `2-4` mü, başka bir şey mi?
2. [ ] Aralık, her iki yolda (`new` ve `old`) geçerli mi?
3. [ ] OCR servisi kalktığı için aralık VLM'e giden sayfaları belirler. PDF'i sayfalara bölmek n8n'de zor (bkz. B.1). PDF'i olduğu gibi gönderebiliyorsak `pageRange`'i prompt'ta "şu sayfalara bak" olarak verebilir miyiz? Test formlarında QR ve IBAN bölümü hep son sayfada.
4. [ ] Aralık PDF dışına taşarsa bugün 400 dönüyor. Yeni akışta ne olsun?

---

## H. Loglama ve gözlem

"Servislerin logu n8n'de kalsın" kararı verildi.

1. [ ] Hangi bilgi loglanacak? `referenceKey`, `formType`, seçilen yol, IBAN adayları (maskeli mi?), `iban_match`, süre.
2. [ ] IBAN'ı loga açık yazmak uygun mu? Maskeleme (`TR12********...`) gerekir mi?
3. [ ] Execution verisi ne kadar süre saklanıyor? 498 benzeri teşhis için yeterli mi?
4. [ ] Sınıflandırıcı kararı ve güveni bir yerde tutulacak mı, ör. callback `output` veya n8n execution?

---

## I. Güvenlik ve temizlik

1. [ ] Workflow export'larında ve `v1_ibanmatcher/docker-compose.yml` içinde API anahtarı düz metin duruyor. Bu anahtarlar döndürülecek mi, n8n credential'a taşınacak mı?
2. [ ] `Fix OCR Encoding` node'u structured çağrıdan önce duruyor ama o noktada `output` yok, yani OCR metnini düzeltmiyor. Türkçe tamiri OCR metnine mi uygulayalım?
3. [ ] `ISVEREN_PROMPT` yazılmış ama hiç çağrılmıyor. İşveren IBAN'ı için bir ihtiyaç var mı, yoksa silinecek mi?
4. [ ] Taşıma bittikten sonra `v1_ibanmatcher` ve `v2` klasörleri arşivlenecek mi? Repoda kalacak mı?

---

## J. Test ve doğrulama

1. [ ] Faz 1 için örnek set: 2–6 Ekim'den 498 IBAN flag reddi ve 551 otomasyon kaydından 20–30'ar tane. Orijinal dosyalara erişim var mı (DYS'den indirilebilir mi)?
2. [ ] Gerçek el yazısı IBAN'lı `old` form örneklerimiz var mı? Bu örnekler "hâlâ otorizasyona düşüyor mu" testi için zorunlu.
3. [ ] 123 "ATF yok" kaydı bu işin kapsamında mı, yoksa ayrı bir iş mi? (E-posta ekinde form bulma sorunu.)
4. [ ] Başarı ölçütü ne? Hedef otomasyon oranı, kabul edilebilir yanlış-pozitif oranı?
5. [ ] Geçiş stratejisi: yeni workflow eski ile paralel mi koşacak (gölge mod), yoksa doğrudan mı geçilecek?

---

## K. İş birimine sorulacaklar

1. [ ] Kutuda gerçek el yazısı IBAN varsa kayıt manuele düşsün mü, yoksa sistem IBAN'ı ile eşleşiyorsa otomasyonda kalsın mı?
2. [ ] QR'lı dijital formda kutu boşsa doğrudan otomasyona gidebilir mi?
3. [ ] Yeni formda IBAN için hangi kontrol adımı olacak? 6. adım kalkacak mı, yoksa başka bir kontrolle mi değişecek?
4. [ ] Eski form ne zamana kadar gelmeye devam edecek? `old` yolu kalıcı mı, geçici mi?

---

## Öncelik sırası

İşi blokaj yapanlar:

1. **B.1, D.0:** Model PDF'i doğrudan görüyor mu? QR n8n'de çözülebilir mi? Bu ikisinin cevabı bütün planı belirliyor. B.2–B.7 ve D.0.1–D.0.3 bunların devamı.
2. **E.1–E.5:** 498 kaydın ham flag değeri ve `new`/`old` dağılımı. Teşhisin doğrulanması.
3. **F.3–F.5:** Çıktı sözleşmesi. Kodlamaya başlamadan kesin olmalı.
4. **C.4, C.6:** Sınıflandırıcı neye bakacak ve emin değilse ne olacak.

Bağımsız olarak hemen başlanabilecek iş: IBAN kuralını (`v1/core/iban.py`, `matcher.py`) JavaScript'e çevirmek ve yerelde `node` ile test etmek.

---

## L. Test dokümanları (`AI ATF GEÇİSİ TESTLERİ`) bulguları

14 PDF, 13 benzersiz. `50382077` iki kez var (dosya adında boşluk farkı, içerik aynı). Hepsi temiz, dijital üretilmiş PDF'ler. El yazısı yok, taranmış kopya yok. Son sayfa her zaman `... AYRILMA TALEP FORMU`, QR orada (iki özdeş QR).

| Senaryo | Dosyalar | Beklenen `iban1` |
|---|---|---|
| 1.1 basılı IBAN dolu | 50355396, 50382050, 50382075, 50382077, 49234917, 49235461, 53641939 | QR idx 6 |
| 3.1 kutucuklu, boş | 44014608, 44014678 | `null` |
| 2.1 hakedişsiz | 57261001, 56482881, 56483326, 56483448 | `true` |
| 1.2 basılı kutu boş | yok | `false` |
| 3.2 kutucuklu, el yazılı | yok | AI'ın okuduğu IBAN |

1. [ ] Dosya adları içerikle uyuşmuyor mu? `49234917` ("hiç İBANI olmayan") ve `49235461` ("tikli İBANI olmayan") dolu basılı IBAN taşıyor ve QR ile aynı. `53641939` ("tikli İBANI olan") için de aynı. Baktığım son sayfa görüntülerinde işaretli kutu yok. Bu adlar ne test etmeyi amaçlıyor?
2. [ ] 1.2 (basılı kutu var ama boş) gerçekte oluşabilir mi? Test setinde QR IBAN'ı boş olan her hakedişli form kutucuklu çıkıyor (2/2). Sistem IBAN'ı yoksa basılı kutu hiç basılmıyor olabilir.
3. [ ] Hakedişsiz formda QR IBAN'ı dolu olabiliyor (`56483448`). Senaryo 2, IBAN doluluğundan önce değerlendirilmeli. Onaylıyor musun?
4. [ ] Teste eklenecekler: el yazılı kutucuk (3.2), basılı kutusu boş form (1.2), basılı IBAN ile QR IBAN'ı farklı form, taranmış/fotoğraflanmış kopya, QR'ı bozuk veya olmayan sayfa, hakedişli formda tikli ayrılma nedeni.
5. [ ] Bu dosyaların metin katmanı var. Gerçek akıştaki taranmış belgelerde OCR okuması farklı olabilir. Testler rasterize edilmiş kopyalarla da yapılmalı mı?
