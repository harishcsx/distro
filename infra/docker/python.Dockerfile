# syntax=docker/dockerfile:1
# One image for the aggregator and every node; behaviour comes from env vars.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    MALLOC_ARENA_MAX=2 FLWR_TELEMETRY_ENABLED=0 PYTHONPATH=/app

WORKDIR /app
COPY requirements.txt .
# CPU wheels keep the image ~1.5 GB smaller. Set TORCH_INDEX="" to use PyPI's
# default (CUDA) wheels, e.g. on a GPU host or where the PyTorch index is blocked.
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
# Optional: behind a TLS-inspecting proxy (common in hospitals), pass its CA as a
# build secret: docker build --secret id=proxy_ca,src=/path/ca.pem ... It is
# used only during this step and is not stored in any image layer.
RUN --mount=type=secret,id=proxy_ca,required=false \
    if [ -s /run/secrets/proxy_ca ]; then export PIP_CERT=/run/secrets/proxy_ca; fi \
    && pip install ${TORCH_INDEX:+--extra-index-url $TORCH_INDEX} -r requirements.txt \
    # grad-cam pulls the GUI OpenCV build, which needs libGL; swap in the headless one
    && pip uninstall -y opencv-python && pip install "opencv-python-headless<5" \
    && python -c "import cv2, torch, flwr, pytorch_grad_cam; print('deps ok', torch.__version__)"
COPY infra/docker/healthcheck.py /usr/local/bin/healthcheck

COPY ml ./ml
COPY services ./services
COPY scripts ./scripts

# Volumes mounted here inherit this ownership on first creation.
RUN useradd --uid 10001 --create-home radiofed \
    && mkdir -p /data /state /certs /artifacts /home/radiofed/.cache \
    && chown -R radiofed:radiofed /data /state /certs /artifacts /home/radiofed
USER radiofed

EXPOSE 8000 8080
CMD ["uvicorn", "services.node.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
