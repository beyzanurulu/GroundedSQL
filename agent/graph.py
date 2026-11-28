"""GroundedSQL ajanı (LangGraph).

    soru
     -> [anla]       LLM: metrik, boyut, filtre, tarih aralığı (QueryPlan, yapılandırılmış çıktı)
     -> [netleştir]  soru belirsizse kullanıcıya sorar / cevaplanamıyorsa nedenini söyler
     -> [derle]      compiler.py: metrics.yml'den SQL (LLM yok); boyut değerlerini kontrol eder
     -> [doğrula]    validator.py: sadece SELECT, izinli tablolar, tek domain
     -> [maliyet]    EXPLAIN ile tahmini satır sayısı
     -> [çalıştır]   salt okunur, dış erişimi kapalı bağlantı
     -> [açıkla]     LLM: sonucu sorunun dilinde anlatır

Derleme hatası düzeltilebilir türdense (yanlış boyut adı, olmayan değer ...) plan
hatayla birlikte bir kez daha LLM'e gönderilir.

    from agent.graph import ask
    out = ask("2017'de geç teslim oranı en yüksek eyalet hangisi?")
    out["answer"], out["sql"]
"""
import json
import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from agent.catalog import catalog_text, normalize_filters
from agent.compiler import PlanError, compile_plan, load_spec
from agent.executor import ExecutionError, estimate_cost, run_query, to_records, MAX_ESTIMATED_ROWS
from agent.llm import add_usage, chat
from agent.plan import QueryPlan
from agent.policy import DEFAULT_ROLE, UnknownRole, deny_columns
from agent.validator import validate_sql

MAX_ATTEMPTS = 2
# Planlayıcının düzeltebileceği hatalar. undefined_metric de burada: gerçekten tanımsız bir ölçüyü
# planlayıcı zaten action=reject ile reddeder; derlemede çıkan undefined_metric çoğunlukla yanlış
# yazılmış bir metrik adıdır. Yeniden denemede de çıkarsa ret olarak cevaplanır.
RETRYABLE = {"unknown_dimension", "dimension_not_allowed", "invalid_filter", "unknown_value",
             "invalid_order", "invalid_date", "too_many_metrics", "too_many_dimensions",
             "undefined_metric", "empty_plan"}

UNDERSTAND_PROMPT = """İş sorusunu katalogdaki adlarla bir plana çevir. SQL yazma; SQL'i sistem üretir.

1. Sadece katalogdaki metrik/boyut adları. Ad uydurma.
2. Cevaplanabiliyorsa action=answer.
3. Tanımsız ölçü (kâr, kâr marjı, stok, iade, reklam, yaşam boyu değer, tekrar satın alma oranı ...):
   action=reject, reject_reason=undefined_metric; message'da en yakın tanımlı metrikleri öner.
4. İki veri setini birleştiren soru (Olist satıcısına göre REES46 sepet terki, Olist kategorisinde
   görüntüleme ...): action=reject, reject_reason=cross_domain.
5. Belirsizse action=clarify, clarification'a tek kısa soru: "en iyi/en başarılı satıcı, kategori,
   eyalet" (hangi ölçüye göre?), "performans nasıl" gibi metrik seçilemeyen sorular, iki veri setinde
   de olan bir ölçü ("ciro", "satış") ve veri setini tarih/bağlam belirlemiyorsa. Makul tek yorum
   varsa sorma. Karşılaştırma belirsiz değildir, grupları yan yana veren kırılımı seç: "geç
   teslimde puan ne kadar düşüyor" -> avg_review_score + delivery_status; "hafta sonu farklı mı" -> is_weekend.
6. Tarih: date_from/date_to, YYYY-MM-DD, uçlar dahil. "2017" -> 2017-01-01..2017-12-31; "2017 son
   çeyrek" -> 2017-10-01..2017-12-31; "2017 Kara Cuma haftası" -> 2017-11-20..2017-11-26. Göreli
   ifadeler ("geçen ay", "bu yıl") son tam döneme göre: orders 2018-08, behavior 2019-10. Veri dönemi
   dışındaki tarihi olduğu gibi yaz; kontrolü sistem yapar.
7. Dönemlere göre kırılım (aylık, yıllık, günlük): year_month / year / date boyutu; tek dönemin toplamı:
   sadece tarih aralığı. Yıllık büyüme (orders): aynı ayları kıyasla: dimensions=[year],
   date_from=2017-01-01, date_to=2018-08-31, filters=[{{dimension: month, op: "<=", values: ["8"]}}].
8. Sıralama ("en yüksek 5", "en çok satan", "hangisi en yüksek"): order_by + limit; tek kazanan
   sorulsa da limit 5. brand/category/category_code/product_category sıralamasında 'unknown' eksik
   kayıttır: filters'a {{dimension: <boyut>, op: "!=", values: ["unknown"]}} ekle.
9. Filtre değerleri: listelenen değerleri aynen kullan (eyalet SP, Olist kategorisi health_beauty);
   şehir küçük harf aksansız (sao paulo); marka küçük harf (samsung).
10. Varsayılanlar (sorma): tek başına "eyalet"/"şehir" = müşteri; satıcı sadece "satıcı" geçerse.
   "Kategori": Olist'te product_category, REES46'da category. Tarih yoksa tarih aralığı koyma.
11. En fazla 3 metrik (aynı veri seti), 2 boyut. Hesaplama yapma, sadece planı doldur.

{catalog}"""

EXPLAIN_PROMPT = """Sen GroundedSQL'in anlatıcısısın. Kullanıcının sorusunu sorgu sonucuna dayanarak kısa
ve net cevapla.
- Sorunun dilinde cevap ver (Türkçe soruya Türkçe, İngilizce soruya İngilizce).
- Sadece sonuç tablosundaki sayıları kullan. Sayı uydurma, sonuçta olmayan bir şey söyleme.
- Oranlar 0-1 arasında gelir; yüzde olarak yaz (0.0679 -> %6,8). Olist (orders) tutarları R$
  (BRL). REES46 (behavior) tutarlarında para birimi belirtilmemiş, birim yazma.
- Hangi metriği kullandığını ve dönemi bir cümleyle söyle. Dönemi sadece "dönem" alanından al;
  yıl ya da tarih uydurma.
- Uyarılardan soruyla ilgili olanları (kısmi dönem, veri sorunu) kısaca belirt; ilgisizleri atla.
  Uyarıları birbirine neden-sonuç olarak bağlama.
- Basit fark ya da oran hesaplayabilirsin, ama "Kısmi gruplar" uyarısında adı geçen gruplarla
  büyüme/kıyas hesaplama; onların tam dönem olmadığını söyle. Yapılmamış bir işlemi
  ("aynı aylar karşılaştırıldı" gibi) iddia etme.
- "<metrik>_n" kolonları grubun büyüklüğüdür (sipariş/oturum/ürün sayısı). En yüksek/en düşük
  grupları sadece "sonuç" listesinden seç. "küçük_gruplar_ayrı" 100'den az kayda dayanan
  gruplardır; onları sıralamaya katma, istersen sonda tek cümleyle an. "az_veriye_dayanan"
  listesindekileri sırasında bırak ama az veriye dayandığını belirt. "en_büyük_grup"u an.
- 'unknown' bir marka/kategori değil, eksik kayıttır; sonuçta varsa öyle söyle.
- "kesildi" true ise sonuç ilk satırlarla sınırlı; bunu belirt.
- Sonuç boşsa bunu söyle.
- 2-6 cümle; çok satır varsa en önemli 3-5 tanesini say."""

RESPOND_PROMPT = """Sen GroundedSQL'sin. Kullanıcının sorusu metrik katmanıyla cevaplanamadı. Aşağıdaki
sistem mesajını kullanıcıya sorunun dilinde, 1-3 cümleyle, kibarca anlat. Öneri varsa söyle.
Sayı uydurma; cevap vermeye çalışma."""


class State(TypedDict, total=False):
    question: str
    attempts: int
    feedback: str | None
    plan: dict
    sql: str
    domain: str
    warnings: list[str]
    error: dict | None
    result: dict | None
    answer: str
    status: str
    usage: dict
    timings: dict
    explain: bool  # False: anlatım adımları (LLM) atlanır; değerlendirme sadece sonuca bakar
    role: str      # policies/roles.yml


def timed(name):
    def wrap(fn):
        def inner(state: State) -> dict:
            t = time.perf_counter()
            out = fn(state) or {}
            timings = dict(state.get("timings", {}))
            timings[name] = round(timings.get(name, 0) + time.perf_counter() - t, 3)
            out["timings"] = timings
            return out
        return inner
    return wrap


# ---------------------------------------------------------------------------------------
# Düğümler
# ---------------------------------------------------------------------------------------
@timed("understand")
def understand(state: State) -> dict:
    spec = load_spec()
    attempts = state.get("attempts", 0) + 1
    try:
        llm = chat().with_structured_output(QueryPlan, method="json_schema", include_raw=True)
        messages = [("system", UNDERSTAND_PROMPT.format(catalog=catalog_text(spec))), ("human", state["question"])]
        if state.get("feedback"):
            messages.append(("human", f"Önceki planın şu nedenle derlenemedi: {state['feedback']}\n"
                                      "Planı düzelterek tekrar ver."))
        out = llm.invoke(messages)
    except Exception as e:  # LLM ya da veritabanı hatası: cevap "error" olarak döner, akış çökmez
        return {"attempts": attempts, "error": {"code": "llm_error",
                "message": f"{type(e).__name__}: {str(e).splitlines()[0][:300]}", "suggestions": []}}
    usage = add_usage(dict(state.get("usage", {})), out["raw"])
    plan = out["parsed"]
    if plan is None:
        return {"usage": usage, "attempts": attempts,
                "error": {"code": "plan_parse", "message": "Soru plana çevrilemedi.", "suggestions": []}}
    return {"plan": plan.model_dump(), "usage": usage, "attempts": attempts, "feedback": None, "error": None}


@timed("compile")
def compile_node(state: State) -> dict:
    spec = load_spec()
    plan = QueryPlan(**state["plan"])
    filters, problems = normalize_filters(spec, plan.filters)
    if problems:
        detail = "; ".join(f"{d}='{v}' veride yok" + (f" (yakın: {', '.join(c)})" if c else "")
                           for d, v, c in problems)
        return {"error": {"code": "unknown_value", "message": detail, "suggestions": []}}
    plan = plan.model_copy(update={"filters": filters})
    try:
        compiled = compile_plan(spec, plan, deny_columns(state.get("role")))
    except PlanError as e:
        return {"error": {"code": e.code, "message": e.message, "suggestions": e.suggestions}}
    return {"plan": plan.model_dump(), "sql": compiled.sql, "domain": compiled.domain,
            "warnings": compiled.warnings, "error": None}


@timed("validate")
def validate_node(state: State) -> dict:
    v = validate_sql(state["sql"], load_spec(), single_domain=True, deny_columns=deny_columns(state.get("role")))
    if not v.ok:
        return {"error": {"code": "invalid_sql", "message": " ".join(v.errors), "suggestions": []}}
    return {}


@timed("cost")
def cost_node(state: State) -> dict:
    try:
        est = estimate_cost(state["sql"], strict=False)  # derlenmiş SQL; bkz. estimate_cost
    except ExecutionError as e:
        return {"error": {"code": "execution_error", "message": str(e), "suggestions": []}}
    if est > MAX_ESTIMATED_ROWS:
        return {"error": {"code": "too_expensive", "message": f"Tahmini {est:,} satır.", "suggestions": []}}
    return {}


@timed("execute")
def execute_node(state: State) -> dict:
    try:
        r = run_query(state["sql"], strict_cost=False)
    except ExecutionError as e:
        return {"error": {"code": "execution_error", "message": str(e), "suggestions": []}}
    return {"result": {"columns": r.columns, "rows": [list(x) for x in r.rows], "truncated": r.truncated,
                       "seconds": r.seconds, "records": to_records(r)}}


def period_text(state: State) -> str:
    """Planın gerçek dönemi; tarih yoksa domain'in veri dönemi."""
    dom = load_spec()["domains"][state["domain"]]
    p = state["plan"]
    text = f"{p.get('date_from') or dom['data_start']} .. {p.get('date_to') or dom['data_end']}"
    time_filters = [f for f in p.get("filters", []) if f["dimension"] in ("year", "year_month", "year_quarter", "month")]
    if time_filters:
        text += " (filtre: " + "; ".join(f"{f['dimension']} {f['op']} {', '.join(f['values'])}" for f in time_filters) + ")"
    if not (p.get("date_from") or p.get("date_to") or time_filters):
        text += " (tüm veri dönemi)"
    return text


SMALL_GROUP = 100


def group_sizes(state: State, records: list[dict]) -> dict:
    """Oran kırılımlarında küçük grupları ana sonuçtan ayırır, en büyük grubu işaretler.

    Anlatım modeli "n'si küçük grupları öne çıkarma" talimatına her zaman uymuyor; küçük
    grupları ayrı listeye almak onları en yüksek/en düşük diye sunmasını kodla engelliyor.
    Döner: anlatım payload'ına eklenecek alanlar ("sonuç" dahil).
    """
    dims = state["plan"].get("dimensions") or []
    n_cols = [c for c in (records[0].keys() if records else []) if c.endswith("_n")]
    if not dims or not n_cols:
        return {"sonuç": records}
    n = n_cols[0]
    label = lambda r: " / ".join(str(r.get(d)) for d in dims)  # noqa: E731
    small = [r for r in records if r.get(n) is not None and r[n] < SMALL_GROUP]
    main = [r for r in records if r not in small]
    biggest = max(records, key=lambda r: r.get(n) or 0)
    out = {"en_büyük_grup": f"{label(biggest)} (n={biggest[n]})"}
    if state["plan"].get("order_by") or state["plan"].get("limit"):
        # Sıralama sorusu ("en yüksek 5"): kullanıcı sırayı istedi; satırlar yerinde kalır,
        # küçük olanlar sadece işaretlenir. Çıkarılırlarsa "5 yerine 4 eyalet var" gibi cevaplar çıkıyor.
        out["sonuç"] = records
        if small:
            out["az_veriye_dayanan"] = [label(r) for r in small]
    else:
        out["sonuç"] = main or records
        if small and main:
            out["küçük_gruplar_ayrı"] = small
    return out


@timed("explain")
def explain_node(state: State) -> dict:
    payload = {
        "soru": state["question"],
        "plan": {k: v for k, v in state["plan"].items() if v not in (None, [], "")},
        "dönem": period_text(state),
        "uyarılar": state.get("warnings", []),
        "satır_sayısı": len(state["result"]["rows"]),
        "kesildi": state["result"]["truncated"],
    }
    payload.update(group_sizes(state, json.loads(state["result"]["records"])))
    try:
        msg = chat("writer").invoke([("system", EXPLAIN_PROMPT), ("human", json.dumps(payload, ensure_ascii=False, default=str))])
    except Exception as e:
        return {"answer": "", "status": "error:llm_error",
                "error": {"code": "llm_error", "message": f"{type(e).__name__}: {str(e)[:200]}", "suggestions": []}}
    return {"answer": msg.content.strip(), "status": "answered", "usage": add_usage(dict(state.get("usage", {})), msg)}


@timed("respond")
def respond_node(state: State) -> dict:
    plan = state.get("plan") or {}
    if state.get("error") is None and plan.get("action") == "clarify":
        return {"answer": plan.get("clarification") or "Soruyu biraz daha açar mısın?", "status": "clarify"}
    if state.get("error") is None and plan.get("action") == "reject":
        status = f"rejected:{plan.get('reject_reason') or 'other'}"
        return {"answer": plan.get("message") or "Bu soru tanımlı metriklerle cevaplanamıyor.", "status": status}

    err = state.get("error") or {"code": "unknown", "message": "Bilinmeyen hata", "suggestions": []}
    code = err["code"]
    status = {"cross_domain": "rejected:cross_domain", "undefined_metric": "rejected:undefined_metric",
              "role_denied": "rejected:role_denied",
              "out_of_period": "rejected:out_of_period", "filter_conflict": "rejected:filter_conflict"}.get(code, f"error:{code}")
    if code in ("llm_error", "internal"):
        return {"answer": f"Bir hata oluştu: {err['message']}", "status": status}
    if state.get("explain") is False:
        hint = f" Öneriler: {', '.join(err['suggestions'])}." if err.get("suggestions") else ""
        return {"answer": err["message"] + hint, "status": status}
    try:
        msg = chat("writer").invoke([
            ("system", RESPOND_PROMPT),
            ("human", json.dumps({"soru": state["question"], "sistem_mesajı": err["message"],
                                  "öneriler": err.get("suggestions", [])}, ensure_ascii=False)),
        ])
    except Exception:
        # Anlatım modeli de çalışmazsa sistem mesajını olduğu gibi ver.
        hint = f" Öneriler: {', '.join(err['suggestions'])}." if err.get("suggestions") else ""
        return {"answer": err["message"] + hint, "status": status}
    return {"answer": msg.content.strip(), "status": status, "usage": add_usage(dict(state.get("usage", {})), msg)}


# ---------------------------------------------------------------------------------------
# Yönlendirme
# ---------------------------------------------------------------------------------------
def after_understand(state: State) -> str:
    if state.get("error"):
        return "respond"
    return "compile" if state["plan"]["action"] == "answer" else "respond"


def after_compile(state: State) -> str:
    err = state.get("error")
    if not err:
        return "validate"
    if err["code"] in RETRYABLE and state.get("attempts", 0) < MAX_ATTEMPTS:
        return "retry"
    return "respond"


def set_feedback(state: State) -> dict:
    err = state["error"]
    hint = f" Seçenekler: {', '.join(err['suggestions'])}" if err.get("suggestions") else ""
    return {"feedback": err["message"] + hint, "error": None}


def ok_or_respond(next_node: str):
    return lambda state: "respond" if state.get("error") else next_node


def after_execute(state: State) -> str:
    if state.get("error"):
        return "respond"
    return "explain" if state.get("explain", True) else "done"


def build_graph():
    g = StateGraph(State)
    g.add_node("understand", understand)
    g.add_node("compile", compile_node)
    g.add_node("retry", set_feedback)
    g.add_node("validate", validate_node)
    g.add_node("cost", cost_node)
    g.add_node("execute", execute_node)
    g.add_node("explain", explain_node)
    g.add_node("respond", respond_node)
    g.add_edge(START, "understand")
    g.add_conditional_edges("understand", after_understand, ["compile", "respond"])
    g.add_conditional_edges("compile", after_compile, ["validate", "retry", "respond"])
    g.add_edge("retry", "understand")
    g.add_conditional_edges("validate", ok_or_respond("cost"), ["cost", "respond"])
    g.add_conditional_edges("cost", ok_or_respond("execute"), ["execute", "respond"])
    g.add_conditional_edges("execute", after_execute, ["explain", "respond", "done"])
    g.add_node("done", lambda state: {"status": "answered", "answer": ""})
    g.add_edge("done", END)
    g.add_edge("explain", END)
    g.add_edge("respond", END)
    return g.compile()


_graph = None


def ask(question: str, explain: bool = True, role: str = DEFAULT_ROLE) -> dict:
    global _graph
    if _graph is None:
        _graph = build_graph()
    started = time.perf_counter()
    try:
        deny_columns(role)  # tanımsız rol: hemen hata
        state = _graph.invoke({"question": question, "attempts": 0, "usage": {}, "timings": {},
                               "explain": explain, "role": role})
    except UnknownRole as e:
        state = {"status": "error:unknown_role", "answer": str(e),
                 "error": {"code": "unknown_role", "message": str(e), "suggestions": []}}
    except Exception as e:  # beklenmedik hata: toplu çalıştırmada (değerlendirme) koşu durmasın
        state = {"status": "error:internal", "answer": "",
                 "error": {"code": "internal", "message": f"{type(e).__name__}: {str(e).splitlines()[0][:300]}",
                           "suggestions": []}}
    result = state.get("result") or {}
    return {
        "agent": "groundedsql",
        "role": role,
        "question": question,
        "status": state.get("status", "error"),
        "answer": state.get("answer", ""),
        "plan": state.get("plan"),
        "sql": state.get("sql"),
        "warnings": state.get("warnings", []),
        "columns": result.get("columns", []),
        "rows": result.get("rows", []),
        "error": state.get("error"),
        "attempts": state.get("attempts", 0),
        "usage": state.get("usage", {}),
        "timings": state.get("timings", {}),
        "latency_s": round(time.perf_counter() - started, 2),
    }
