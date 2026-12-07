FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HEADLESS=true \
    HOME=/tmp \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

RUN pip install --no-cache-dir fastapi uvicorn pydantic pillow playwright && \
    playwright install --with-deps chromium && \
    chmod -R 755 /ms-playwright

COPY . .
RUN mkdir -p /app/audits/runs && chmod -R 777 /app/audits

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
