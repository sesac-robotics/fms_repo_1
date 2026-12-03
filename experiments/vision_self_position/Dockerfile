FROM python:3.12-slim-bookworm

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY source/localization_runtime.zip ./
RUN python -m zipfile -e localization_runtime.zip . && rm localization_runtime.zip
COPY src/evaluate_localization_docker.py ./
COPY fixtures/ /fixtures/

ENV PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python", "/app/evaluate_localization_docker.py"]
