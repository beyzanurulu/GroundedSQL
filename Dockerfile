# GroundedSQL: API (FastAPI) ve arayüz (Streamlit) için tek imaj.
#
#   python scripts/build_demo_db.py                     # demo/warehouse.duckdb (~260 MB)
#   docker build -t groundedsql .
#   docker run -p 8501:8501 -e GROQ_API_KEY=... groundedsql              # arayüz
#   docker run -p 8000:8000 -e GROQ_API_KEY=... groundedsql api          # API
#
# Demo veritabanı git'te yok (büyük). Render gibi depodan derleyen bir ortamda
# DEMO_DB_URL build argümanıyla indirilir (ör. GitHub release eki).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1 \
    DUCKDB_PATH=/app/demo/warehouse.duckdb \
    METRICS_OVERRIDES=/app/demo/metrics_overrides.yml \
    QUERY_MEMORY_LIMIT=300MB \
    QUERY_MAX_TEMP=500MB \
    MAX_CONCURRENT_QUERIES=1

WORKDIR /app
COPY requirements-app.txt .
RUN pip install -r requirements-app.txt

COPY agent/ agent/
COPY api/ api/
COPY app/ app/
COPY metrics/ metrics/
COPY policies/ policies/
COPY demo/ demo/
COPY docker/start.sh /app/start.sh

ARG DEMO_DB_URL=""
RUN if [ ! -f demo/warehouse.duckdb ]; then \
      if [ -z "$DEMO_DB_URL" ]; then echo "demo/warehouse.duckdb yok ve DEMO_DB_URL verilmedi" && exit 1; fi; \
      python -c "import urllib.request, sys; urllib.request.urlretrieve(sys.argv[1], 'demo/warehouse.duckdb')" "$DEMO_DB_URL"; \
    fi \
 && chmod +x /app/start.sh \
 && useradd --create-home app && chown -R app /app
USER app

EXPOSE 8000 8501
ENTRYPOINT ["/app/start.sh"]
CMD ["ui"]
