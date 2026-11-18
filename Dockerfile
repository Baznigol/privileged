# The online version of Privileged (D-052). Built and run by Fly.io; see docs/deploy.md.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml ./
COPY app ./app
COPY evals ./evals
RUN pip install -e . && useradd --system --no-create-home privileged

COPY config ./config
COPY web ./web
COPY extension ./extension

# No secrets are baked in: the key and demo password come from Fly secrets at run time.
EXPOSE 8000
# The volume at /data is root-owned; hand it to the app user, then drop root for good.
CMD ["sh", "-c", "mkdir -p /data && chown -R privileged:privileged /data && exec setpriv --reuid=privileged --regid=privileged --init-groups uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
