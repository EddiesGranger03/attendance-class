FROM python:3.11-slim

WORKDIR /app

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source code
COPY . .

# Expose port
EXPOSE 8000

# Run FastAPI with Uvicorn (1 worker by default).
# Scale with env WEB_CONCURRENCY=N (uvicorn reads it). Each worker has its own DB pool
# (DB_POOL_SIZE + DB_MAX_OVERFLOW, default 5+10): keep N * 15 below the DB connection limit.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
