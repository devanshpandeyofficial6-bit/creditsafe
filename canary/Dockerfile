FROM mcr.microsoft.com/playwright/python:v1.66.0-noble
WORKDIR /canary
ENV PYTHONUNBUFFERED=1
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir --break-system-packages -r requirements.txt && \
    pip install --no-cache-dir --break-system-packages --upgrade setuptools==84.2.1 && \
    pip uninstall -y --break-system-packages virtualenv pip
COPY canary.py deep_canary.py .
CMD ["python", "canary.py"]
