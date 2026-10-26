# İstek ve cevap

İstek kabul edilir, sonuç `callbackUrl` adresine POST edilir.

`iban_match`:

- `true` → iki IBAN eşleşti. Kullanılacak alan `iban1_ai`
- `false` → eşleşmedi. Kullanılacak alan `iban2_ai`
- `null` → yalnız V2. Karşılaştırılacak ikinci değer yok. V1'de `null` gitmez.

IBAN yoksa alan `""` olur.

## İstek

```json
{
  "file": "<base64 veya data-URL>",
  "referenceKey": "5449427/3001",
  "callbackUrl": "https://.../ocr/save-ocr-response",
  "formType": "V1",
  "pageRange": "26",
  "distanceThreshold": 2
}
```

`file`, `referenceKey`, `callbackUrl`, `formType` zorunlu. `formType` `V1` veya `V2` (`v1` kabul).

`pageRange` yalnız V1: `26` veya `2-5`. Boşsa tüm sayfalar. Aralık dosyadaki sayfa sayısından büyükse dosyanın tamamı kullanılır. `distanceThreshold` yoksa 2.

| formType | HTTP | Gövde |
|---|---|---|
| V1 | 200 | `{ "status": "processing", "message": "Request accepted" }` |
| V2 | 202 | aynı |
| geçersiz | 400 | `{ "status": "error", "message": "formType V1 veya V2 olmali" }` |

400'de callback yok.

## Callback

```json
{
  "referenceKey": "5449427/3001",
  "output": {
    "iban_match": true,
    "iban1_ai": "TR33...",
    "iban2_ai": "TR79..."
  }
}
```

V2 cevabında bu üç alanın yanında formun diğer alanları ve `Company: "GENAI"` vardır.

`iban1_ai` sistem IBAN'ı, `iban2_ai` kutu IBAN'ı. Eşik varsayılan 2.

### V1

`iban_match` yalnız `true` veya `false` olur.

| Sistem IBAN | Kutu IBAN | `iban_match` | Alanlar |
|---|---|---|---|
| var | var, mesafe ≤ eşik | `true` | ayrı durur, kullanılan `iban1_ai` |
| var | var, mesafe > eşik | `false` | ayrı durur, kullanılan `iban2_ai` |
| var | yok | `false` | `iban2_ai` = `iban1_ai` |
| yok | var | `false` | `iban2_ai` durur |
| yok | yok | `false` | ikisi de `""` |

### V2

Formda ikinci IBAN alanı yoktur. Okunan IBAN hem `iban1_ai` hem `iban2_ai` içine yazılır. `iban_match` V1 ile aynıdır: eşleşme varsa `true`, yoksa `false`, karşılaştırılacak değer yoksa `null`.

```json
{
  "iban_match": null,
  "iban1_ai": "TR33...",
  "iban2_ai": "TR33..."
}
```

V1 hata verirse:

```json
{ "referenceKey": "5449427/3001", "output": { "error": "request_failed" } }
```

V2 hata verse de form alanları döner. IBAN alanları `null` ve `""` gelir.
