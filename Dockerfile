
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .
COPY transactions.json .
COPY physical_stock.json .

CMD ["python", "main.py"]
