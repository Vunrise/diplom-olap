FROM python:3.12-slim-bookworm
WORKDIR /application
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY manage.py schema.sql ./
COPY demo ./demo
EXPOSE 8000
CMD ["sh", "-c", "python manage.py prepare && exec python -m uvicorn app.asgi:application --host 0.0.0.0 --port 8000"]
