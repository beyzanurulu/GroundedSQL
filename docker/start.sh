#!/bin/sh
# ui  : Streamlit (Render $PORT verir, yoksa 8501); ajanı doğrudan çağırır ya da API_URL'e gider
# api : FastAPI (Render $PORT verir, yoksa 8000)
set -e
case "${1:-ui}" in
  api) exec uvicorn api.main:app --host 0.0.0.0 --port "${PORT:-8000}" ;;
  ui)  exec streamlit run app/ui.py --server.address 0.0.0.0 --server.port "${PORT:-8501}" \
         --server.headless true --browser.gatherUsageStats false ;;
  *)   exec "$@" ;;
esac
