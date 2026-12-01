# CodeGuard AI v2 — API image (Podman / OCI)
FROM docker.io/library/python:3.12.9-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/app/data

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY analyzer ./analyzer
COPY llm ./llm
COPY reports ./reports
COPY backend ./backend
COPY database ./database
COPY ingestion ./ingestion
COPY rag ./rag
COPY scripts ./scripts
COPY frontend ./frontend
COPY evaluation ./evaluation

RUN mkdir -p /app/data && chown -R appuser:appuser /app/data
USER appuser
# Tree-sitter grammars are downloaded (checksum-verified) on first use: fetch them at build time instead.
RUN python -c "from tree_sitter_language_pack import get_parser; [get_parser(l) for l in ('javascript', 'typescript', 'tsx')]"

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--timeout-graceful-shutdown", "20"]
