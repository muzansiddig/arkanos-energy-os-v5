FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    adduser --disabled-password --gecos "" arkanos

COPY arkanos_energy_os_v5_0.py ui_frontend.py migrate_v4_3_to_v5_0.py db_layer.py backup_manager.py security_engine.py data_platform.py accounting_gl.py connectors.py ./
COPY migrations ./migrations

USER arkanos

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["uvicorn", "arkanos_energy_os_v5_0:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
