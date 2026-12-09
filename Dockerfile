# Slim base image: smaller attack surface, faster pulls -- a real
# production consideration, not just a default choice.
FROM python:3.12-slim

WORKDIR /app

# Copy requirements first so Docker's layer cache is reused unless
# dependencies actually change -- code edits shouldn't force a full
# pip install on every rebuild.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY migrations/ ./migrations/
COPY alembic.ini .

EXPOSE 8000

# Run migrations, THEN start the app. If migrations fail, the container
# fails to start rather than serving traffic against a stale/broken
# schema -- fail fast and loud, not silently.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
