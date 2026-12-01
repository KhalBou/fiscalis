# Fiscalis — image de production pour un serveur interne.
# Les données (base SQLite, pièces) vivent dans des volumes : elles ne sont jamais dans l'image.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Europe/Paris \
    FISCALIS_DATABASE_URL=sqlite:////app/data/fiscalis.db \
    FISCALIS_UPLOADS_DIR=/app/uploads

# Police Unicode (bordereaux PDF) et fuseau horaire
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core tzdata curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN useradd --create-home --uid 1000 fiscalis \
    && mkdir -p /app/data /app/uploads \
    && chown -R fiscalis:fiscalis /app
USER fiscalis

VOLUME ["/app/data", "/app/uploads"]
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS http://localhost:8501/_stcore/health || exit 1

CMD ["streamlit", "run", "streamlit_app.py", "--server.address=0.0.0.0", "--server.port=8501", \
     "--server.headless=true", "--browser.gatherUsageStats=false"]
