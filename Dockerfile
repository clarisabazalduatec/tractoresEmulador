FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements-unity.txt .
RUN pip install --no-cache-dir -r requirements-unity.txt
COPY src ./src
COPY config ./config
EXPOSE 8000
CMD ["python", "-m", "src.unity_server", "--host", "0.0.0.0", "--port", "8000", "--architecture", "improved", "--density", "0.10", "--seed", "0"]