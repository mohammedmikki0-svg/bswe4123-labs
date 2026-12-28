# One image for all Python services; compose.yaml chooses the command.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
WORKDIR /app

# Libraries first: this layer is reused when only the code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Unprivileged user, and a data folder it can write to.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir /data && chown appuser:appuser /data

# Only the needed files.
COPY *.py exams.csv ./
COPY consumers/*.py consumers/

USER appuser
CMD ["python", "-c", "print('choose a command in compose.yaml')"]
