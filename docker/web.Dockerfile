# The browser demo as a container image: the page of https://vin-ocr-demo.pages.dev/, served on
# port 8080 by static-web-server. Build from the repository root:
#   docker build -f docker/web.Dockerfile -t vin-ocr-web .                                 # from source
#   docker build -f docker/web.Dockerfile --build-context dist=demo/dist -t vin-ocr-web .  # from a finished demo/dist
#   docker run --rm -p 8080:8080 vin-ocr-web      # then open http://localhost:8080
# Stages: wasm (the Rust core as WebAssembly, README step 5), models (the reader's models and
# RapidOCR's models for the other engines), site (demo/build.mjs), dist (the finished files) and
# the server. A build from source has no sample photos, because they are not in this repository.
# Drop your own photo on the page.

FROM rust:1.100.1-bookworm AS wasm
ARG WASM_BINDGEN=0.2.130
RUN rustup target add wasm32-unknown-unknown \
 && cargo install --locked wasm-bindgen-cli --version ${WASM_BINDGEN}
COPY extract/vin/rs /w/extract/vin/rs
WORKDIR /w/extract/vin/rs
RUN cargo build --release -p vinread-wasm --target wasm32-unknown-unknown \
 && wasm-bindgen --target web --out-name vinread --out-dir pkg target/wasm32-unknown-unknown/release/vinread_wasm.wasm

FROM python:3.12-slim-bookworm AS models
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
ENV UV_NO_CACHE=1
WORKDIR /w
COPY extract/vin/make_models.py extract/vin/models.sha256 extract/vin/
COPY browser/prepare_models.py browser/
RUN uv run --no-project --python 3.12 --with numpy --with onnx python extract/vin/make_models.py \
      --out extract/vin/models --tags det_v6tiny det_v6small rec_v6small rec_v6tiny \
 && uv run --no-project --python 3.12 --with rapidocr==3.10.1 --with onnxruntime==1.32.0 --with onnx \
      python browser/prepare_models.py demo/.build/models extract/vin/models

FROM node:22.21.1-bookworm-slim AS site
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
WORKDIR /w/demo
COPY demo/package.json demo/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY demo/build.mjs ./
COPY demo/src src
COPY --from=wasm /w/extract/vin/rs/pkg /w/extract/vin/rs/pkg
COPY --from=models /w/demo/.build/models .build/models
RUN mkdir -p .build/samples && echo '[]' > .build/samples/samples.json && node build.mjs

FROM scratch AS dist
COPY --from=site /w/demo/dist/ /

FROM ghcr.io/static-web-server/static-web-server:2.44.3
COPY docker/web.toml /etc/sws.toml
COPY --from=dist / /public/
ENV SERVER_CONFIG_FILE=/etc/sws.toml
EXPOSE 8080
