FROM python:3.12.16-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS api
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements-api.txt .
RUN pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check -r requirements-api.txt
COPY alembic.ini ./
COPY migrations migrations
COPY models/live models/live
COPY reports/week3_results.json reports/
COPY src/knownlogin_api src/knownlogin_api
RUN useradd --no-create-home app
USER app
# The API reads X-Forwarded-For itself, and only from TRUSTED_PROXIES.
CMD ["uvicorn", "--factory", "knownlogin_api.main:create_app", "--host", "0.0.0.0", \
     "--no-proxy-headers", "--no-server-header"]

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
USER app
CMD ["pytest", "-q", "-p", "no:cacheprovider", "tests_api"]
