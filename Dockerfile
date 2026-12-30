FROM openvino/ubuntu24_dev:2026.5.1

USER root
WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3-venv \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/script2video
ENV PATH="/opt/script2video/bin:${PATH}" \
    PYTHONUNBUFFERED=1

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir "torch>=2.1,<2.16" --index-url https://download.pytorch.org/whl/cpu \
    && python -m pip install --no-cache-dir -r requirements.txt "openvino==2026.5.1"

COPY script2video ./script2video
COPY prompts ./prompts
COPY convert_model.py render_cli.py ./

ENTRYPOINT []
CMD ["python", "-m", "script2video.app"]
