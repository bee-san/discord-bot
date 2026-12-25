FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes --only-binary :all: -r requirements.txt
COPY main.py config.toml ./
COPY cogs cogs
COPY data data
COPY uhb uhb

RUN useradd --create-home uhb
USER uhb

CMD ["python", "main.py"]
