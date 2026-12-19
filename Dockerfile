# Catalyst v2 image (026 section 4; 6B.5). One image, several process kinds: web (gunicorn on the proxy's unix
# socket, no access log), worker and fetcher (manage.py run_worker with --exclude / --only), migrate (manage.py
# migrate as the owner role). Two targets: `production` carries the application only; `staging` adds the two
# synthetic fakes staging is allowed to use (6B.1). Secrets never enter a layer; they are mounted at run time.
FROM cgr.dev/chainguard/wolfi-base@sha256:28c39be5a5e1e9b85081c10740e8495f6518a865b23bc6a486637c4b21e74b43 AS runtime
# Every apk add names the official Wolfi repository; see scripts/install_python_runtime.sh.
COPY scripts/install_python_runtime.sh /tmp/install_python_runtime.sh
RUN sh /tmp/install_python_runtime.sh && rm /tmp/install_python_runtime.sh
# Security floor (CVE-2026-124709, High): the pinned base carries openssl-4.0 4.0.3-r8; take 4.0.4-r0 or later.
RUN apk add --no-cache --repositories-file /dev/null -X https://packages.wolfi.dev/os 'openssl-4.0-libcrypto>=4.0.4-r0' 'openssl-4.0-libssl>=4.0.4-r0'
# Security floor (CVE-2026-136270 and CVE-2026-146838, High): the pinned base carries glibc 2.44-r26; take 2.44-r34 or later.
RUN apk add --no-cache --repositories-file /dev/null -X https://packages.wolfi.dev/os 'glibc-2.44>=2.44-r34' 'glibc-2.44-locale-posix>=2.44-r34' 'ld-linux-2.44>=2.44-r34' 'libcrypt1-2.44>=2.44-r34'

FROM runtime AS test-runtime
RUN apk add --no-cache --repositories-file /dev/null -X https://packages.wolfi.dev/os openssl-4.0 bash git coreutils

FROM runtime AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=config.settings CATALYST_STATIC_ROOT=/app/static
RUN apk add --no-cache --repositories-file /dev/null -X https://packages.wolfi.dev/os shadow coreutils \
    && python3.14 -m venv /opt/catalyst-python
ENV PATH="/opt/catalyst-python/bin:${PATH}"
RUN groupadd --system --gid 10001 catalyst \
    && useradd --system --uid 10001 --gid catalyst --no-create-home --shell /usr/sbin/nologin catalyst
WORKDIR /app
COPY requirements/base.txt requirements/base.txt
RUN pip install --require-hashes --no-deps --only-binary=:all: -r requirements/base.txt
COPY manage.py ./
COPY accounts/ accounts/
COPY agreements/ agreements/
COPY applications/ applications/
COPY assessments/ assessments/
COPY config/ config/
COPY correspondence/ correspondence/
COPY crm/ crm/
COPY erasure/ erasure/
COPY firstgen/ firstgen/
COPY provisioning/ provisioning/
COPY workflow/ workflow/
COPY scripts/provision_db_roles.py scripts/provision_db_roles.py
# Static files are collected at build time with throwaway values: collectstatic reads no secret and no database.
RUN CATALYST_ENV=development CATALYST_SECRET_KEY=build-only-not-a-secret CATALYST_VERIFICATION_KEY=build-only-other \
    CATALYST_DB_NAME=x CATALYST_DB_USER=x CATALYST_DB_PASSWORD=x CATALYST_DB_HOST=x CATALYST_CHALLENGE_LIFETIME_SECONDS=3600 \
    CATALYST_PUBLIC_BASE_URL=https://build.invalid python manage.py collectstatic --noinput --verbosity 0
ARG CATALYST_COMMIT=unknown
LABEL org.opencontainers.image.revision=$CATALYST_COMMIT \
      org.opencontainers.image.source=https://github.com/intent-solutions-io/catalyst-onboarding-v2
RUN echo "$CATALYST_COMMIT" > /app/COMMIT && chmod -R a-w /app \
    && install -d -o catalyst -g catalyst -m 0750 /run/catalyst \
    && install -d -o catalyst -g catalyst -m 0700 /var/lib/catalyst/mail \
    && install -d -o catalyst -g catalyst -m 0755 /srv/static \
    && install -d -o catalyst -g catalyst -m 0700 /var/lib/catalyst/backups /var/lib/catalyst/custody \
    && install -d -o catalyst -g catalyst -m 0700 /var/lib/catalyst/effects
# Mount points (6B.5b): the web socket's directory, shared only with the proxy's group; the private file mail sink;
# the static copy the proxy serves. A named volume takes these owners and modes on first use.
USER catalyst
# No --access-logfile: gunicorn writes no access log unless told to, and links carry bearer tokens (026 section 8).
# --umask 0o117 (octal: gunicorn reads a bare 117 as decimal) makes the socket 0660 (the proxy's group only, 026 section 4); --worker-tmp-dir /dev/shm because the
# root filesystem is read-only; errors go to stderr at warning level (PR #65 review).
CMD ["gunicorn", "config.wsgi:application", "--bind", "unix:/run/catalyst/web.sock", "--umask", "0o117", \
     "--worker-tmp-dir", "/dev/shm", "--workers", "3", "--timeout", "30", "--error-logfile", "-", "--log-level", "warning"]

FROM base AS staging
USER root
COPY tests/__init__.py tests/mxroute_fake.py tests/documenso_fake.py tests/
RUN chmod -R a-w /app/tests
USER catalyst

FROM base AS production
