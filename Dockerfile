# One image for the three children and the orchestrator; the command picks the role.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 \
    CHILD_DEVICE=cpu
RUN pip install --no-cache-dir torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu
COPY requirements-serve.txt .
RUN pip install --no-cache-dir -r requirements-serve.txt
COPY common/ common/
COPY policy/ policy/
COPY registry/ registry/
COPY children/ children/
COPY orchestrator/ orchestrator/
COPY services/ services/
COPY config/ config/
# models/ is mounted read-only at run time (trained weights are not baked into the image)
RUN useradd -m checkpoint && mkdir -p var && chown checkpoint var
USER checkpoint
