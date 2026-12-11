# Chitra: a slideshow page for an old iPad, served from your Immich. CPU only, ~100 MB.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FRAME_DATA_DIR=/data
RUN groupadd --gid 1000 frame && useradd --uid 1000 --gid frame --no-create-home --shell /usr/sbin/nologin frame
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN mkdir -p /data && chown frame:frame /data
USER frame
EXPOSE 8780 8781
HEALTHCHECK --interval=30s --timeout=8s --start-period=15s --retries=3 \
  CMD ["python", "-m", "app.healthcheck"]
CMD ["python", "-m", "app.main"]
