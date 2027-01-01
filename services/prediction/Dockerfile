FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY services/prediction/requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt && pip check
COPY shared ./shared
COPY services/backend/auth.py ./services/backend/auth.py
COPY services/prediction/v2 ./services/prediction/v2
COPY ml/v2 ./ml/v2
COPY ml/v3 ./ml/v3
COPY ml/v31 ./ml/v31
COPY services/prediction/v3 ./services/prediction/v3
COPY pipelines/batch ./pipelines/batch
RUN chmod -R u=rwX,go=rX /app
ENV PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
USER 1000:1000
RUN python -c "import ml.v31.search, services.prediction.v3.app, ml.v2.preprocessing, xgboost, services.prediction.v2.app"
EXPOSE 8000
CMD ["uvicorn", "services.prediction.v2.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
