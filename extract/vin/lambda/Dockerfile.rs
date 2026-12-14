# The candidate reader (Rust, extract/vin/rs) as a container Lambda on provided.al2023.
# Everything is built on Amazon Linux 2023 (glibc 2.34), so the binary and the library run on Lambda.
#   docker build -f extract/vin/lambda/Dockerfile.rs -t vin-cand-rs .                          # minimal ONNX Runtime
#   docker build -f extract/vin/lambda/Dockerfile.rs --build-arg FEATURES=tract -t vin-cand-rs:tract .   # pure Rust
# Stages:
#   models  slim PP-OCR models (make_models.py), converted to ORT format, and the operator list
#   ortmin  ONNX Runtime built from source with only those operators (--minimal_build; 8 MB
#           instead of 35 MB; measured on the dev host: RSS after init 54 MB instead of 79 MB, peak 112
#           instead of 145 MB, about 30% more CPU). Used below 256 MB (VIN_MIN_ORT_BELOW_MB).
# The reader's work limits follow the MemorySize by themselves (rs/core/src/cfg.rs, PIPELINE.md).
#   build   the Rust binary (vinread) as the custom runtime's bootstrap
# Check: LOCK=none extract/vin/lambda/rie_smoke.sh vin-cand-rs 128 <photo folder>
ARG ORT=1.32.0
# SHA-256 of onnxruntime-linux-x64-${ORT}.tgz (GitHub release; the same on the control host and the dev host, 2026-12-14)
ARG ORT_SHA256=bb169b7e374731730d2ae406fb39de7be4b315f413a9132efe896261c31bb503

FROM public.ecr.aws/lambda/python:3.12 AS models
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ARG ORT
RUN uv pip install --system --no-cache numpy onnx onnxruntime==${ORT}
COPY extract/vin/make_models.py extract/vin/models.sha256 /m/
RUN python /m/make_models.py --out /m/models --tags det_v6tiny det_v6small rec_v6small rec_v6tiny && rm -rf /m/models/src \
 && python -m onnxruntime.tools.convert_onnx_models_to_ort /m/models --optimization_style Fixed

FROM public.ecr.aws/lambda/python:3.12 AS ortmin
ARG ORT
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
RUN dnf install -y gcc-c++ git tar gzip make which patch && dnf clean all && uv pip install --system --no-cache "cmake<4" ninja flatbuffers
COPY --from=models /m/models/required_operators.config /ops.config
RUN git clone -q --depth 1 --branch v${ORT} --recursive https://github.com/microsoft/onnxruntime /ort \
 && cd /ort && ./build.sh --config Release --build_shared_lib --minimal_build --disable_ml_ops \
      --include_ops_by_config /ops.config --parallel --skip_tests --skip_submodule_sync --allow_running_as_root \
      --cmake_extra_defines onnxruntime_BUILD_UNIT_TESTS=OFF \
 && cp -L build/Linux/Release/libonnxruntime.so /libonnxruntime.so && strip /libonnxruntime.so && rm -rf /ort

FROM public.ecr.aws/amazonlinux/amazonlinux:2023 AS build
ARG FEATURES=ort
ARG ORT
ARG ORT_SHA256
RUN dnf install -y gcc tar gzip jemalloc && dnf clean all && cp -L /usr/lib64/libjemalloc.so.2 /libjemalloc.so.2 \
 && curl --proto =https --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain stable \
 && curl -sSfL -o /tmp/ort.tgz https://github.com/microsoft/onnxruntime/releases/download/v${ORT}/onnxruntime-linux-x64-${ORT}.tgz \
 && echo "${ORT_SHA256}  /tmp/ort.tgz" | sha256sum -c - && tar -xzf /tmp/ort.tgz -C /opt && rm /tmp/ort.tgz \
 && cp -L /opt/onnxruntime-linux-x64-${ORT}/lib/libonnxruntime.so /libonnxruntime-full.so
COPY extract/vin/rs /src
RUN cd /src && . /root/.cargo/env && cargo build --locked --release -p vinread --no-default-features --features ${FEATURES} \
 && cp target/release/vinread /bootstrap

FROM public.ecr.aws/lambda/provided:al2023
ARG FEATURES=ort
COPY --from=build /bootstrap /var/runtime/bootstrap
COPY --from=build /libonnxruntime-full.so /var/runtime/libonnxruntime.so
COPY --from=build /libjemalloc.so.2 /var/runtime/libjemalloc.so.2
COPY --from=ortmin /libonnxruntime.so /var/runtime/libonnxruntime-min.so
COPY --from=models /m/models/ /var/task/models/
# the release library with .onnx models; below 256 MB the minimal library with ORT-format models.
# jemalloc (Amazon Linux 2023 package) as the process's malloc: glibc 2.34 keeps the freed
# buffers of ONNX Runtime's runs and the peak grows over a warm container's photos (40 dev photos
# on the control host: 160 MB with glibc, 125 MB with jemalloc, the same CPU; docs/RESULTS.md)
# One arena and no thread caches: with 2 workers the peak is about 10 MB lower, and one worker's
# CPU does not change (40 dev photos on the control host).
ENV VIN_MODELS=/var/task/models VIN_BACKEND=${FEATURES} ORT_DYLIB_PATH=/var/runtime/libonnxruntime.so \
    VIN_ORT_MIN_DYLIB=/var/runtime/libonnxruntime-min.so VIN_MODEL_EXT=onnx LD_PRELOAD=/var/runtime/libjemalloc.so.2 \
    MALLOC_CONF=narenas:1,tcache:false
CMD ["vinread"]
