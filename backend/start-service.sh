#!/bin/sh
set -eu

case "${SERVICE_ROLE:-api}" in
  api)
    exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}"
    ;;
  worker)
    exec celery -A tasks.celery_app worker --loglevel=info \
      --concurrency="${CELERY_CONCURRENCY:-1}" -Q video_processing,celery
    ;;
  beat)
    exec celery -A tasks.celery_app beat --loglevel=info \
      --schedule=/tmp/klipshort-ai/celerybeat-schedule
    ;;
  *)
    echo 'SERVICE_ROLE must be api, worker, or beat.' >&2
    exit 1
    ;;
esac
