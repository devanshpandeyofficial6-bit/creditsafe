FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY server.py .
RUN useradd -r logger
USER logger
CMD ["python", "server.py"]
