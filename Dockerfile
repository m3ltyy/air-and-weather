FROM python:3.12-slim
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY src src
COPY sql sql
COPY tests tests
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
