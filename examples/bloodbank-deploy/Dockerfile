# syntax=docker/dockerfile:1
# Vercel Container Runtime image for a Blood-compiled Blood Bank API.
# The binary is built for Linux x86_64 inside the image (Blood needs Clang 16+
# at build time; Ubuntu 24.04 ships Clang 18). Vercel builds this Dockerfile
# when the project framework is set to "container" (see README.md).
FROM ubuntu:24.04 AS build

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git clang \
 && rm -rf /var/lib/apt/lists/*

ARG BLOOD_VERSION=0.0.23
RUN curl -fsSL "https://raw.githubusercontent.com/anomalyco/blood/v${BLOOD_VERSION}/tools/install/install.sh" -o /tmp/install-blood.sh \
 && sh /tmp/install-blood.sh --version "${BLOOD_VERSION}" \
 && rm /tmp/install-blood.sh
ENV PATH="/root/.blood/bin:${PATH}"

WORKDIR /src
COPY . .

# Entry point of the Blood Bank API package (hyper-blood or bloodyapi backend).
ARG API_ENTRY=bloodbank_hyper.main
# "generic" avoids x86-64-v3 (AVX2) instructions that some function CPUs lack.
ARG BLOOD_CPU=generic
RUN if [ -f package.lock ]; then blood pkg fetch; fi \
 && BLOOD_CPU="${BLOOD_CPU}" blood build "${API_ENTRY}" --release -o /out/bloodbank-api \
 && ls -l /out/bloodbank-api

FROM ubuntu:24.04 AS runtime

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY --from=build /out/bloodbank-api /usr/local/bin/bloodbank-api

# Vercel routes to port 80 unless the project sets PORT. The Blood server must
# listen on 0.0.0.0:$PORT and use BLOODBANK_DB as its SQLite path (default /tmp).
ENV PORT=8080 \
    BLOODBANK_DB=/tmp/bloodbank.db
EXPOSE 8080
CMD ["/usr/local/bin/bloodbank-api"]
