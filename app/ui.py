"""GroundedSQL arayüzü (Streamlit).

    streamlit run app/ui.py                                  # ajanı doğrudan çağırır
    API_URL=http://localhost:8000 streamlit run app/ui.py    # API üzerinden

Paylaşılabilir link: ?q=<soru>&role=seller_team&compare=1 açılınca soru kendiliğinden sorulur.
"""
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

API_URL = os.environ.get("API_URL")
EXAMPLES = [
    "2017'de geç teslim oranı en yüksek 5 eyalet hangileri?",
    "Geç teslim edilen siparişlerde yorum puanı ne kadar düşüyor?",
    "Ekim 2019'da electronics kategorisinde en çok satın alınan 5 marka hangisi?",
    "2018'in ilk 8 ayında GMV, 2017'nin aynı dönemine göre nasıl değişti?",
    "2017'de kâr marjı en yüksek kategori hangisi?",
    "Olist satıcı eyaletine göre REES46 sepet terk oranı nedir?",
    "En iyi satıcı kim?",
]
STATUS_TEXT = {
    "answered": ("Cevaplandı", "success"),
    "clarify": ("Netleştirme gerekiyor", "info"),
    "rejected:undefined_metric": ("Tanımlı metrik yok", "warning"),
    "rejected:cross_domain": ("İki veri seti birbirine bağlı değil", "warning"),
    "rejected:out_of_period": ("Veri dönemi dışında", "warning"),
    "rejected:filter_conflict": ("Filtre metrikle çelişiyor", "warning"),
    "rejected:role_denied": ("Bu rol bu veriyi göremez", "warning"),
}

st.set_page_config(page_title="GroundedSQL", page_icon="📊", layout="wide")


@st.cache_data
def roles() -> dict:
    if API_URL:
        import httpx
        return httpx.get(f"{API_URL}/roles", timeout=30).json()
    from agent.policy import load_roles
    return load_roles()


def ask(question: str, role: str, agent: str) -> dict:
    if API_URL:
        import httpx
        r = httpx.post(f"{API_URL}/ask", json={"question": question, "role": role, "agent": agent}, timeout=180)
        r.raise_for_status()
        return r.json()
    if agent == "baseline":
        from agent.baseline import ask as run
    else:
        from agent.graph import ask as run
    out = run(question, role=role)
    plan = out.get("plan") or {}
    return {**out, "metrics": plan.get("metrics") or [], "dimensions": plan.get("dimensions") or [],
            "tokens": (out.get("usage") or {}).get("total_tokens", 0)}


def show(out: dict) -> None:
    label, kind = STATUS_TEXT.get(out["status"], (out["status"], "error"))
    getattr(st, kind)(label)
    st.markdown(out.get("answer") or "")
    if out.get("rows"):
        df = pd.DataFrame(out["rows"], columns=out["columns"])
        st.dataframe(df, use_container_width=True, hide_index=True)
    cols = st.columns(3)
    cols[0].metric("Süre", f"{out.get('latency_s', 0):.1f} sn")
    cols[1].metric("Token", f"{out.get('tokens', 0):,}")
    cols[2].metric("Metrik", ", ".join(out.get("metrics") or []) or "-")
    if out.get("warnings"):
        with st.expander(f"Uyarılar ({len(out['warnings'])})"):
            for w in out["warnings"]:
                st.write("- " + w)
    if out.get("sql"):
        with st.expander("SQL'i göster"):
            st.code(out["sql"], language="sql")


st.title("GroundedSQL")
st.caption("İş sorularını tanımlı metriklere dayanarak cevaplar. LLM sadece metrik, kırılım ve filtreyi seçer; "
           "SQL'i kod üretir. Veri: Olist (2016-2018) ve REES46 (Ekim 2019); iki veri seti birbirine bağlı değil.")

params = st.query_params
if "q" in params and "question" not in st.session_state:
    st.session_state["question"] = params["q"]

with st.sidebar:
    role_names = list(roles())
    default_role = params.get("role", "analyst")
    role = st.selectbox("Rol", role_names, index=role_names.index(default_role) if default_role in role_names else 0)
    hidden = roles()[role].get("deny_columns") or []
    st.caption("Gizli kolonlar: " + (", ".join(hidden) if hidden else "yok"))
    compare = st.toggle("Düz text-to-SQL ile karşılaştır", value=params.get("compare") == "1")
    st.divider()
    st.caption("Örnek sorular")
    for ex in EXAMPLES:
        if st.button(ex, use_container_width=True):
            st.session_state["question"] = ex

question = st.text_input("Soru", key="question", placeholder="ör. 2018'de aylık GMV nasıl değişti?")
auto = "q" in params and not st.session_state.get("auto_done")
if (st.button("Sor", type="primary") or auto) and question.strip():
    st.session_state["auto_done"] = True
    if compare:
        left, right = st.columns(2)
        with left:
            st.subheader("GroundedSQL")
            with st.spinner("Düşünüyor..."):
                show(ask(question, role, "groundedsql"))
        with right:
            st.subheader("Düz text-to-SQL")
            with st.spinner("Düşünüyor..."):
                show(ask(question, role, "baseline"))
    else:
        with st.spinner("Düşünüyor..."):
            show(ask(question, role, "groundedsql"))
