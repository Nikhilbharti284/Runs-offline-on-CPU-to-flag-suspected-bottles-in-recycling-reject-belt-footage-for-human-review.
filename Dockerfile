FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY models models
COPY audit.py .
COPY tools tools
ENV PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python", "audit.py"]
