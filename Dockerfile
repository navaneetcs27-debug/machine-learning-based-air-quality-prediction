FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    HOST=0.0.0.0

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir \
      fastapi>=0.110.0 \
      "uvicorn[standard]>=0.28.0" \
      numpy>=1.26.0 \
      scipy>=1.12.0 \
      xgboost>=2.1.0 \
      joblib>=1.3.0 \
      pydantic>=2.6.0 && \
    pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch>=2.2.0

COPY . .

EXPOSE 7860

CMD ["python", "run_server.py"]
