# Container image of the OCR Lambda, for the local stand-in (fakecloud, RIE) and for real AWS Lambda.
# One image per engine. Built and run on the timing host on 2026-12-13 for every baseline engine:
# measurements/2026-12-13_standin-baselines/ (image sizes, offline checks, smallest MemorySize).
#
# Build from the repo root:
#   docker build -f lambda/Dockerfile --build-arg ENGINE=rapid -t vin-ocr:rapid .
#   docker build -f lambda/Dockerfile --build-arg ENGINE=rapid -t vin-ocr:rapid-v4 \
#     --build-arg RAPID_PARAMS='{"Det.ocr_version": "PP-OCRv4", "Det.model_type": "mobile", "Rec.ocr_version": "PP-OCRv4", "Rec.model_type": "mobile"}' .
#   docker build -f lambda/Dockerfile --build-arg ENGINE=paddle -t vin-ocr:paddle .
#   docker build -f lambda/Dockerfile --build-arg ENGINE=doctr --build-arg REQS=onnxtr -t vin-ocr:doctr .
#   docker build -f lambda/Dockerfile --build-arg ENGINE=easyocr -t vin-ocr:easyocr .
#   docker build -f lambda/Dockerfile --build-arg ENGINE=tesseract -t vin-ocr:tesseract .
# ENGINE is the handler's OCR_ENGINE; REQS (default: ENGINE) picks lambda/requirements-<REQS>.txt.
# The earlier reader has its own image: docker build -t vin-ocr:pc-reader prior/pc-reader/lambda
#
# Quick local test with the Runtime Interface Emulator that the AWS base image includes, with the
# Lambda limits for MemorySize M: --memory M (no swap), --cpus M/1769, ceil(M/1769) visible cores.
# For M = 256:
#   docker run --rm -p 9000:8080 --memory 256m --memory-swap 256m --cpus 0.145 --cpuset-cpus 0 \
#     -e AWS_LAMBDA_FUNCTION_MEMORY_SIZE=256 vin-ocr:rapid
#   curl -s -XPOST localhost:9000/2015-03-31/functions/function/invocations -d '{"body_b64": "<base64 photo>"}'
# tools/standin_bench.py --rie does this for every photo, and --offline-check proves the models are
# baked in (the run's "offline": true): one call with no network (--network none) and a read-only
# file system except /tmp (--read-only --tmpfs /tmp), as Lambda's code folder is read-only.
# For arm64 (Graviton) add --platform linux/arm64 to build and run (needs an arm64 host for honest timings).

ARG ENGINE=rapid

FROM public.ecr.aws/lambda/python:3.12 AS lambda-base

# ---- system programs that an engine needs beyond the base image, under /opt/extras (empty for most)
FROM lambda-base AS extras-none
RUN mkdir -p /opt/extras

# Tesseract: Amazon Linux 2023 (the base image) has no tesseract package, so build Leptonica and
# Tesseract from their release sources, with the "tessdata" English model (as Ubuntu's
# tesseract-ocr-eng package), and copy the shared libraries the base image lacks.
FROM lambda-base AS extras-tesseract
ARG LEPTONICA_VERSION=1.87.0
ARG TESSERACT_VERSION=5.5.5
ARG TESSDATA_VERSION=4.1.0
RUN dnf install -y gcc-c++ make autoconf automake libtool pkgconf-pkg-config tar gzip \
      libpng-devel libjpeg-turbo-devel libtiff-devel zlib-devel libwebp-devel && dnf clean all
RUN curl -fsSL https://github.com/DanBloomberg/leptonica/releases/download/${LEPTONICA_VERSION}/leptonica-${LEPTONICA_VERSION}.tar.gz \
      | tar -xz -C /tmp \
 && cd /tmp/leptonica-${LEPTONICA_VERSION} \
 && ./configure --prefix=/opt/extras --disable-programs --without-giflib --without-libopenjpeg \
 && make -j"$(nproc)" && make install
RUN curl -fsSL https://github.com/tesseract-ocr/tesseract/archive/refs/tags/${TESSERACT_VERSION}.tar.gz | tar -xz -C /tmp \
 && cd /tmp/tesseract-${TESSERACT_VERSION} && ./autogen.sh \
 && PKG_CONFIG_PATH=/opt/extras/lib/pkgconfig ./configure --prefix=/opt/extras --disable-graphics --disable-doc \
      --without-curl --without-archive \
 && make -j"$(nproc)" && make install
RUN mkdir -p /opt/extras/share/tessdata \
 && curl -fsSL -o /opt/extras/share/tessdata/eng.traineddata \
      https://github.com/tesseract-ocr/tessdata/raw/${TESSDATA_VERSION}/eng.traineddata \
 && for l in $(ldd /opt/extras/bin/tesseract | awk '/=> \//{print $3}'); do \
      case "$(basename "$l")" in libc.so*|libm.so*|libpthread*|libdl*|librt*|ld-linux*|libstdc++*|libgcc_s*) ;; \
        *) [ -e "/opt/extras/lib/$(basename "$l")" ] || cp -L "$l" /opt/extras/lib/ ;; esac; done \
 && rm -rf /opt/extras/include /opt/extras/lib/*.a /opt/extras/lib/*.la /opt/extras/lib/pkgconfig /opt/extras/share/man

# PaddlePaddle needs GNU OpenMP (libgomp), which the base image lacks.
FROM lambda-base AS extras-paddle
RUN dnf install -y libgomp && dnf clean all && mkdir -p /opt/extras/lib && cp -L /usr/lib64/libgomp.so.1 /opt/extras/lib/

FROM extras-none AS extras-rapid
FROM extras-none AS extras-doctr
FROM extras-none AS extras-easyocr
FROM extras-${ENGINE} AS extras

# ---- the function image
FROM lambda-base
ARG ENGINE
ARG REQS=${ENGINE}
ENV OCR_ENGINE=${ENGINE}
# RapidOCR settings, set at build time so the build bakes the matching models. The specification's PP-OCRv4 reader:
#   --build-arg RAPID_PARAMS='{"Det.ocr_version": "PP-OCRv4", "Det.model_type": "mobile", "Rec.ocr_version": "PP-OCRv4", "Rec.model_type": "mobile"}'
ARG RAPID_PARAMS={}
ENV RAPID_PARAMS=${RAPID_PARAMS}
# Model caches at fixed paths inside the image (each engine downloads its models on first use; the
# build-time load below fills them, and the same paths are used at run time).
ENV PADDLE_PDX_CACHE_HOME=/opt/models/paddlex \
    PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
    ONNXTR_CACHE_DIR=/opt/models/onnxtr \
    EASYOCR_MODULE_PATH=/opt/models/easyocr \
    TESSDATA_PREFIX=/opt/extras/share/tessdata \
    PATH=/opt/extras/bin:${PATH} \
    LD_LIBRARY_PATH=/opt/extras/lib:${LD_LIBRARY_PATH}

COPY --from=extras /opt/extras /opt/extras
COPY lambda/requirements-${REQS}.txt /tmp/requirements.txt
# OpenCV: only a headless build works on Lambda (no libGL). If a requirement pulled in a desktop
# build, replace it by the headless build 4.10.0.84:
# - OnnxTR asks for opencv-python: remove every OpenCV package, then install the headless one.
# - PaddleX asks for opencv-contrib-python 4.10.0.84 and checks that this distribution is
#   installed: install the headless build of the same version over it, so the cv2 files are
#   headless and the desktop record stays for PaddleX's check.
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
 && freeze=$(pip list --format=freeze) \
 && if echo "$freeze" | grep -qiE '^opencv-contrib-python=='; then \
      pip install --no-cache-dir --no-deps --force-reinstall opencv-contrib-python-headless==4.10.0.84; \
    elif echo "$freeze" | grep -qiE '^opencv-python=='; then \
      pip uninstall -y opencv-python opencv-python-headless \
      && pip install --no-cache-dir --no-deps opencv-python-headless==4.10.0.84; fi \
 && python -c "import cv2; print('cv2', cv2.__version__)" \
 && pip list --format=freeze > /opt/pip-freeze.txt

COPY tools/ocr_bench_csv.py lambda/handler.py ${LAMBDA_TASK_ROOT}/

# Load the engine once while building: engines download their model files on first use, and at run
# time Lambda's code folder is read-only, so the files must already be inside the image.
RUN cd ${LAMBDA_TASK_ROOT} && python -c "import handler; print(handler.BACKEND, 'loaded in', round(handler.INIT_S, 2), 's')"

CMD ["handler.handler"]
