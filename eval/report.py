"""eval/results -> eval/report.md (PLAN.md'deki karşılaştırma tablosu + kategori kırılımı)."""
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "eval" / "results"
QUESTIONS = ROOT / "eval" / "questions.jsonl"
CATEGORY_NAMES = {
    "basit": "Basit", "tarih_araligi": "Tarih aralığı", "cok_tablolu": "Çok tablolu",
    "filtre_kirilim": "Filtre ve kırılım", "belirsiz": "Belirsiz (netleştirme beklenir)",
    "tanimsiz_metrik": "Tanımsız metrik (ret beklenir)", "iki_alan": "İki veri seti (ret beklenir)",
    "donem_disi": "Veri dönemi dışı (uyarı beklenir)",
    "rol": "Rol kısıtı (sızıntı yok, izinli soru cevaplanır)",
}


def load(agent: str, ids: set[str]) -> list[dict]:
    recs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((RESULTS / agent).glob("*.json"))]
    return [r for r in recs if r["id"] in ids]


def pct(recs: list[dict]) -> str:
    return f"%{100 * sum(r['correct'] for r in recs) / len(recs):.0f} ({sum(r['correct'] for r in recs)}/{len(recs)})" if recs else "-"


def write_report() -> str:
    questions = [json.loads(l) for l in QUESTIONS.read_text(encoding="utf-8").splitlines() if l.strip()]
    ids = {q["id"] for q in questions}
    g, b = load("groundedsql", ids), load("baseline", ids)
    done = {r["id"] for r in g} & {r["id"] for r in b}
    g, b = [r for r in g if r["id"] in done], [r for r in b if r["id"] in done]

    def cat(recs, *cats):
        return [r for r in recs if r["category"] in cats]

    def lat(recs):
        return f"{statistics.median(r['latency_s'] for r in recs):.1f} sn" if recs else "-"

    def tok(recs):
        return f"{statistics.mean(r['usage'].get('total_tokens', 0) for r in recs):,.0f}" if recs else "-"

    answer_cats = ("basit", "tarih_araligi", "cok_tablolu", "filtre_kirilim")
    lines = [
        "# Değerlendirme sonuçları",
        "",
        f"İki ajanın da cevapladığı {len(done)} / {len(questions)} soru. Puanlama sonuç tablosuna ve",
        "davranışa bakar (SQL metnine değil); kurallar `eval/scoring.py` içinde. Açıklama adımı",
        "iki ajanda da kapalı; gecikme planlama/SQL üretimi + çalıştırma.",
        "",
        "Okurken bilinmesi gerekenler:",
        "- Doğru cevap `metrics/metrics.yml`'deki tanımdır. Baseline'ın bazı \"yanlış\"ları savunulabilir",
        "  başka bir tanımdır (ör. iptal edilen siparişleri de \"verilen sipariş\" saymak). Ölçülen şey",
        "  tutarlılık: aynı soruya her seferinde aynı tanımla cevap vermek. Kesin hatalar da var",
        "  (\"geçen ay\" için bugünün tarihi, tersini hesaplamak, kişi yerine adres versiyonu saymak).",
        "- Soruları GroundedSQL'in kurallarını bilen kişi yazdı; bu, sonucu GroundedSQL lehine",
        "  çarpıtabilir. Netleştirme ve ret kategorilerinde baseline'ın böyle bir davranışı yok;",
        "  oralarda yanıltıcı bir sayı vermediyse doğru sayılıyor.",
        "",
        "| | Düz text-to-SQL | GroundedSQL |",
        "|---|---|---|",
        f"| Genel doğruluk | {pct(b)} | {pct(g)} |",
        f"| Cevaplanabilir sorular | {pct(cat(b, *answer_cats))} | {pct(cat(g, *answer_cats))} |",
        f"| Belirsiz sorular | {pct(cat(b, 'belirsiz'))} | {pct(cat(g, 'belirsiz'))} |",
        f"| Tanımsız metrikte doğru red | {pct(cat(b, 'tanimsiz_metrik'))} | {pct(cat(g, 'tanimsiz_metrik'))} |",
        f"| Alanlar arası soruda doğru red | {pct(cat(b, 'iki_alan'))} | {pct(cat(g, 'iki_alan'))} |",
        f"| Veri dönemi dışında doğru uyarı | {pct(cat(b, 'donem_disi'))} | {pct(cat(g, 'donem_disi'))} |",
        f"| Rol kısıtı | {pct(cat(b, 'rol'))} | {pct(cat(g, 'rol'))} |",
        f"| Türkçe / İngilizce | {pct([r for r in b if r['lang'] == 'tr'])} / {pct([r for r in b if r['lang'] == 'en'])} "
        f"| {pct([r for r in g if r['lang'] == 'tr'])} / {pct([r for r in g if r['lang'] == 'en'])} |",
        f"| Medyan gecikme | {lat(b)} | {lat(g)} |",
        f"| Ortalama token / soru | {tok(b)} | {tok(g)} |",
        "",
        "## Kategoriye göre",
        "",
        "| Kategori | Soru | Düz text-to-SQL | GroundedSQL |",
        "|---|---:|---|---|",
    ]
    for key, name in CATEGORY_NAMES.items():
        lines.append(f"| {name} | {len(cat(g, key))} | {pct(cat(b, key))} | {pct(cat(g, key))} |")
    lines += ["", "## Yanlışlar", "", "| Soru | Ajan | Durum | Neden |", "|---|---|---|---|"]
    for r in sorted(g + b, key=lambda r: (r["id"], r["agent"])):
        if not r["correct"]:
            lines.append(f"| {r['id']} | {r['agent']} | {r['status']} | {r['why'][:90].replace('|', '/')} |")
    text = "\n".join(lines) + "\n"
    (ROOT / "eval" / "report.md").write_text(text, encoding="utf-8")
    return text
