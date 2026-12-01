FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# Static files are collected into the image and served by WhiteNoise under gunicorn.
# The code stays root-owned (read-only for the app user); only bind-mounted data is written.
RUN python manage.py collectstatic --noinput \
    && useradd --create-home --uid 1000 app

# Run gunicorn and the Celery worker unprivileged. uid 1000 matches the default WSL/Linux
# user, so files written to the ./data bind mount stay owned by that host user.
USER app

EXPOSE 8000
CMD ["gunicorn", "mysite.wsgi:application", "-b", "0.0.0.0:8000"]
