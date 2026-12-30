FROM mcr.microsoft.com/playwright/python:v1.49.1-noble
WORKDIR /canary
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY canary.py .
CMD ["python", "canary.py"]
