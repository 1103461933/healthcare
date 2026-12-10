
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Copy both dependency files
COPY requirements.txt requirements-phase2.txt ./

# Install Phase 2 dependencies
RUN pip install --no-cache-dir -r requirements-phase2.txt

# Copy application source code
COPY app ./app
COPY data ./data

# Create non-root user
RUN useradd --create-home appuser && \
    chown -R appuser:appuser /app

USER appuser

EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
