FROM python:3.13-slim-bookworm
WORKDIR /service
ARG TARGETARCH
COPY backend/requirements.linux*.lock /locks/
RUN case "${TARGETARCH:-amd64}" in \
        amd64) lock=/locks/requirements.linux.lock ;; \
        arm64) lock=/locks/requirements.linux-arm64.lock ;; \
        *) exit 1 ;; \
    esac \
    && pip install --no-cache-dir --require-hashes -r "$lock" \
    && useradd --uid 10001 --no-create-home dideban
COPY backend/app app
COPY sources sources
COPY scripts/verify/e2e_live.py scripts/verify/source_research.py scripts/verify/
ENV PYTHONPATH=/service
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001
