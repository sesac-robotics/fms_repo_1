FROM ros:jazzy-ros-base-noble
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv libglib2.0-0 && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/light-env
ENV PATH="/opt/light-env/bin:${PATH}"
WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY scripts /app/scripts
COPY temporal /app/temporal
COPY models/pinky_light.onnx models/runtime_config.json /app/models/
ENTRYPOINT ["python", "/app/scripts/infer.py"]
CMD ["--help"]
