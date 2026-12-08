FROM python:3.11-slim

ARG SERVICE

ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY services/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY services/prediction/requirements.txt /tmp/prediction-requirements.txt
RUN if [ "$SERVICE" = "prediction" ]; then pip install --no-cache-dir -r /tmp/prediction-requirements.txt; fi

COPY services/shared ./shared
COPY services/${SERVICE} ./${SERVICE}
COPY frontend ./frontend

ENV SERVICE=${SERVICE}

RUN mkdir -p /app/data

EXPOSE 8000

CMD ["sh", "-c", "uvicorn ${SERVICE}.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
