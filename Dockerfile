FROM node:26.15.1-alpine@sha256:5f34ae846dc28d3666d2929d94301a3cf79ca946c36f467525ee869dfb171e33 AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY web/ ./
COPY docs/brand /docs/brand
# Only the browser demo reads these.
COPY models/live /models/live
COPY reports/week3_results.json reports/cutoffs.json /reports/
RUN npm run build

# The browser demo for GitHub Pages. To look at it at http://localhost:8080/KnownLogin/:
# docker build --target pages --tag knownlogin-pages . && docker run --rm -p 127.0.0.1:8080:8080 knownlogin-pages
FROM web AS pages
RUN npm run build:pages
USER node
CMD ["node", "serve-pages.mjs"]

FROM python:3.12.16-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS api
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements-api.txt .
RUN pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check -r requirements-api.txt
COPY alembic.ini ./
COPY migrations migrations
COPY models/live models/live
COPY reports/week3_results.json reports/cutoffs.json reports/
COPY src/knownlogin_api src/knownlogin_api
COPY --from=web /web/dist web/dist
RUN useradd --no-create-home app && mkdir logs && chown app logs
USER app
# No access log, because it names IP addresses: see safe_log.py.
# The API reads X-Forwarded-For itself, and only from TRUSTED_PROXIES.
CMD ["uvicorn", "--factory", "knownlogin_api.main:create_app", "--host", "0.0.0.0", \
     "--no-proxy-headers", "--no-server-header", "--no-access-log"]

FROM api AS test
USER root
COPY requirements-test.txt .
RUN pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check -r requirements-test.txt
COPY pyproject.toml compose.yaml ./
COPY configs configs
COPY src/knownlogin src/knownlogin
COPY scripts scripts
COPY tests tests
COPY tests_api tests_api
COPY web/tests/scoring-cases.json web/tests/
USER app
CMD ["pytest", "-q", "-p", "no:cacheprovider", "tests_api"]

# The browser tests, in Chromium and Firefox.
FROM mcr.microsoft.com/playwright:v1.66.1-noble@sha256:6e51ecafc37cbc4a35e851b5610767561f89e7f0de7d2e91032b74a24f854199 AS web-test
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY web/ ./
COPY models/live /models/live
COPY reports/week3_results.json reports/cutoffs.json /reports/
COPY --from=pages /web/dist-pages dist-pages
USER pwuser
CMD ["npx", "playwright", "test"]
