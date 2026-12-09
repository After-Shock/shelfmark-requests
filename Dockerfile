ARG TARGETPLATFORM
ARG TARGETARCH
ARG BUILDPLATFORM
ARG BUILDARCH

# Frontend build stage (Node 24 LTS).
FROM --platform=$BUILDPLATFORM node:24-alpine AS frontend-builder

RUN echo "BUILDPLATFORM=$BUILDPLATFORM BUILDARCH=$BUILDARCH TARGETPLATFORM=$TARGETPLATFORM TARGETARCH=$TARGETARCH"

WORKDIR /frontend

COPY src/frontend/package*.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci

COPY src/frontend/ ./
RUN npm run build

# Python runtime base
FROM python:3.12-slim-trixie AS base

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ENV DEBIAN_FRONTEND=noninteractive \
    DOCKERMODE=true \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONIOENCODING=UTF-8 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=100 \
    NAME=Shelfmark \
    PYTHONPATH=/app \
    LANG=en_US.UTF-8 \
    LANGUAGE=en_US:en \
    LC_ALL=en_US.UTF-8 \
    FLASK_PORT=8084

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    locales tzdata \
    curl \
    dumb-init \
    zip iputils-ping \
    gosu \
    sudo && \
    apt-get purge -y --auto-remove -o APT::AutoRemove::RecommendsImportant=false && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/* && \
    ln -snf /usr/share/zoneinfo/UTC /etc/localtime && echo UTC > /etc/timezone && \
    sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen && \
    locale-gen en_US.UTF-8 && \
    echo "LC_ALL=en_US.UTF-8" >> /etc/environment && \
    echo "LANG=en_US.UTF-8" > /etc/locale.conf

WORKDIR /app

COPY requirements-base.txt requirements-shelfmark.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements-base.txt

EXPOSE ${FLASK_PORT}

HEALTHCHECK --interval=60s --timeout=60s --start-period=60s --retries=3 \
    CMD curl -sf http://localhost:${FLASK_PORT}/api/health > /dev/null || exit 1

ENTRYPOINT ["/usr/bin/dumb-init", "--"]


FROM base AS shelfmark

# --- Chromium (current trixie-security build, unpinned) ---
# CHROMIUM_REFRESH busts this layer's build cache so rebuilds pick up new Chromium security releases.
# Chrome 144+ requires --enable-unsafe-swiftshader for WebGL in Docker.
ARG CHROMIUM_REFRESH=unset

RUN echo "chromium refresh: ${CHROMIUM_REFRESH}" && \
    apt-get update -o Acquire::Retries=5 && \
    apt-get install -y --no-install-recommends -o Acquire::Retries=5 \
    xvfb \
    chromium \
    chromium-common \
    libtk8.6 \
    libtcl8.6 \
    unrar-free && \
    ln -sf /usr/bin/unrar-free /usr/bin/unrar && \
    apt-get purge -y --auto-remove -o APT::AutoRemove::RecommendsImportant=false && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements-shelfmark.txt && \
    rm -rf "$(python -c 'import selenium, os; print(os.path.dirname(selenium.__file__))')/webdriver/common/"*/selenium-manager*

RUN chmod -R o+rx /usr/bin/chromium && \
    chmod -R o+rwx "$(python -c 'import seleniumbase, os; print(os.path.dirname(seleniumbase.__file__))')/drivers/"

# Copy application code & built frontend LAST so code edits never bust apt/Chromium/pip caches.
COPY . .
COPY --from=frontend-builder /frontend/dist /app/frontend-dist

RUN mkdir -p /var/log/shelfmark /books && \
    chmod +x /app/entrypoint.sh /app/genDebug.sh

ARG BUILD_VERSION
ENV BUILD_VERSION=${BUILD_VERSION}
ARG RELEASE_VERSION
ENV RELEASE_VERSION=${RELEASE_VERSION}

CMD ["/app/entrypoint.sh"]
