# Minimal image that serves the cogworks Plan over HTTP.
# Build context is the repository root:
#   docker build -f examples/04_deployed_service/Dockerfile -t cogworks-service .
FROM python:3.12-slim

WORKDIR /app
COPY . /app

# Core + only the service example's extra deps (fastapi/uvicorn).
RUN pip install --no-cache-dir -e ".[service-example]"

EXPOSE 8000
# The example dir starts with a digit, so it isn't an importable package name;
# --app-dir lets uvicorn load app.py by path instead.
CMD ["uvicorn", "app:app", "--app-dir", "examples/04_deployed_service", "--host", "0.0.0.0", "--port", "8000"]
