FROM python:3.14-slim

WORKDIR /app

COPY requirements_executor.txt .
RUN pip install --no-cache-dir -r requirements_executor.txt

RUN useradd -m -u 1001 executor
USER executor

COPY code_executor/executor_service.py .

EXPOSE 8001
CMD ["python", "executor_service.py"]
