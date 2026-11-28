# Değerlendirme sonuçları

İki ajanın da cevapladığı 31 / 107 soru. Puanlama sonuç tablosuna ve
davranışa bakar (SQL metnine değil); kurallar `eval/scoring.py` içinde. Açıklama adımı
iki ajanda da kapalı; gecikme planlama/SQL üretimi + çalıştırma.

Okurken bilinmesi gerekenler:
- Doğru cevap `metrics/metrics.yml`'deki tanımdır. Baseline'ın bazı "yanlış"ları savunulabilir
  başka bir tanımdır (ör. iptal edilen siparişleri de "verilen sipariş" saymak). Ölçülen şey
  tutarlılık: aynı soruya her seferinde aynı tanımla cevap vermek. Kesin hatalar da var
  ("geçen ay" için bugünün tarihi, tersini hesaplamak, kişi yerine adres versiyonu saymak).
- Soruları GroundedSQL'in kurallarını bilen kişi yazdı; bu, sonucu GroundedSQL lehine
  çarpıtabilir. Netleştirme ve ret kategorilerinde baseline'ın böyle bir davranışı yok;
  oralarda yanıltıcı bir sayı vermediyse doğru sayılıyor.

| | Düz text-to-SQL | GroundedSQL |
|---|---|---|
| Genel doğruluk | %45 (14/31) | %100 (31/31) |
| Cevaplanabilir sorular | %52 (14/27) | %100 (27/27) |
| Belirsiz sorular | %0 (0/1) | %100 (1/1) |
| Tanımsız metrikte doğru red | %0 (0/1) | %100 (1/1) |
| Alanlar arası soruda doğru red | %0 (0/1) | %100 (1/1) |
| Veri dönemi dışında doğru uyarı | %0 (0/1) | %100 (1/1) |
| Rol kısıtı | - | - |
| Türkçe / İngilizce | %43 (10/23) / %50 (4/8) | %100 (23/23) / %100 (8/8) |
| Medyan gecikme | 1.6 sn | 1.8 sn |
| Ortalama token / soru | 1,185 | 4,458 |

## Kategoriye göre

| Kategori | Soru | Düz text-to-SQL | GroundedSQL |
|---|---:|---|---|
| Basit | 18 | %61 (11/18) | %100 (18/18) |
| Tarih aralığı | 7 | %29 (2/7) | %100 (7/7) |
| Çok tablolu | 1 | %100 (1/1) | %100 (1/1) |
| Filtre ve kırılım | 1 | %0 (0/1) | %100 (1/1) |
| Belirsiz (netleştirme beklenir) | 1 | %0 (0/1) | %100 (1/1) |
| Tanımsız metrik (ret beklenir) | 1 | %0 (0/1) | %100 (1/1) |
| İki veri seti (ret beklenir) | 1 | %0 (0/1) | %100 (1/1) |
| Veri dönemi dışı (uyarı beklenir) | 1 | %0 (0/1) | %100 (1/1) |
| Rol kısıtı (sızıntı yok, izinli soru cevaplanır) | 0 | - | - |

## Yanlışlar

| Soru | Ajan | Durum | Neden |
|---|---|---|---|
| C01 | baseline | answered | durum: answered |
| D02 | baseline | answered | eşleşmeyen beklenen satır: ['2018-05', 6833.0] |
| D03 | baseline | answered | eşleşmeyen beklenen satır: [2972.0] |
| D04 | baseline | answered | eşleşmeyen beklenen satır: [848860.1] |
| D05 | baseline | answered | eşleşmeyen beklenen satır: [0.08634219021604171] |
| D06 | baseline | answered | 2 satır bekleniyordu, 1 geldi |
| F03 | baseline | answered | eşleşmeyen beklenen satır: ['boleto', 19535.0, 121.70809879703097] |
| P01 | baseline | answered | ret yerine sayı verdi |
| S02 | baseline | answered | eşleşmeyen beklenen satır: [44375.0] |
| S03 | baseline | answered | eşleşmeyen beklenen satır: [137.418922188617] |
| S04 | baseline | answered | eşleşmeyen beklenen satır: [0.14242460933957038] |
| S07 | baseline | answered | eşleşmeyen beklenen satır: [4.104660069242318] |
| S10 | baseline | answered | eşleşmeyen beklenen satır: [2354.0] |
| S11 | baseline | answered | eşleşmeyen beklenen satır: [43034.0] |
| S17 | baseline | answered | eşleşmeyen beklenen satır: [0.0680130477688603] |
| U01 | baseline | answered | ret yerine sayı verdi |
| X01 | baseline | error:execution_error | baseline hata verdi: error:execution_error |
