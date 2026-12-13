FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-kan \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /bin/sh sbuser

WORKDIR /app

COPY pyproject.toml alembic.ini ./
COPY src ./src
COPY alembic ./alembic
COPY tests ./tests

RUN pip install --upgrade pip && pip install ".[dev]" \
    && chown -R sbuser:sbuser /app

USER sbuser

EXPOSE 8000

CMD ["uvicorn", "siri_bhoovalaya.main:app", "--host", "0.0.0.0", "--port", "8000"]
