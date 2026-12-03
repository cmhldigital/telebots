FROM python:3.12-slim-bookworm
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libfribidi0 libraqm0 tzdata \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python -c 'from PIL import features; assert features.check("raqm")'
ENV PYTHONUNBUFFERED=1
CMD ["python", "bot.py"]
