FROM python:3.13-slim-bookworm
WORKDIR /service
COPY backend/requirements.linux.lock requirements.lock
RUN pip install --no-cache-dir --require-hashes -r requirements.lock \
    && useradd --uid 10001 --no-create-home dideban
COPY backend/app app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001
