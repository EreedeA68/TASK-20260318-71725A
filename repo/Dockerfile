# syntax=docker/dockerfile:1.4
# ─────────────────────────────────────────────────────────────────────────────
# Medical Operations and Process Governance Middle Platform
# Container image used for the API service AND for running the test suite.
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.11-slim

# Prevent Python from writing .pyc files and force stdout/stderr to be unbuffered
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# System dependencies:
#   - libpq5 / build deps for psycopg2
#   - netcat for wait-for-postgres loop in entrypoints
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libpq-dev \
        netcat-openbsd \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Working directory
WORKDIR /app

# Install Python dependencies first to leverage Docker layer caching
COPY requirements.txt ./
RUN pip install --upgrade pip \
 && pip install -r requirements.txt \
 && pip install pytest pytest-cov pytest-asyncio httpx

# Copy the full project
COPY . .

# Expose the API port
EXPOSE 8000

# Default command launches the API.  Overridden by docker-compose for the
# dedicated test-runner service.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
