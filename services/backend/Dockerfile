FROM python:3.11-slim
WORKDIR /app
COPY services/backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY shared ./shared
COPY services/backend ./services/backend
RUN chmod -R u=rwX,go=rX /app/shared /app/services
EXPOSE 8001
CMD ["uvicorn", "services.backend.main:app", "--host", "0.0.0.0", "--port", "8001"]
