# frontend service image. Build context: services/frontend/
ARG PYTHON_IMAGE=python:3.12-slim

# --- build stage: install dependencies into a virtual environment ---
FROM ${PYTHON_IMAGE} AS build
WORKDIR /app
COPY requirements.txt .
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

# --- runtime stage: only the venv and the app code ---
FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH \
    PORT=8080
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY app.py gunicorn.conf.py ./
COPY templates/ templates/
COPY static/ static/
# Run as an unprivileged user (numeric so Kubernetes can verify runAsNonRoot).
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"]
CMD ["gunicorn", "--config", "gunicorn.conf.py", "app:create_app()"]
