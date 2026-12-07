FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    SQL_DIR=/app/sql \
    DOCS_DIR=/app/docs \
    DATA_DIR=/app/data \
    TZ=Europe/Paris

WORKDIR /app/etl

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py ./

# Utilisateur non-root ; UID 1000 pour que docs/index.html généré via le volume
# appartienne à l'utilisateur hôte standard sous Linux.
RUN useradd --uid 1000 --create-home atlas \
    && mkdir -p /app/docs /app/data \
    && chown -R atlas:atlas /app
USER atlas

# Pipeline complet : acquisition → RFM / Pareto / churn → rapport GitHub Pages
CMD ["sh", "-c", "python generate_or_load_data.py && python rfm_pareto_churn.py && python export_static_report.py"]
