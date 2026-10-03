FROM python:3.11-slim-bookworm

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY portal ./portal

ENV PYTHONUNBUFFERED=1
EXPOSE 8100
# --proxy-headers: detrás de cloudflared la IP real llega en CF-Connecting-IP.
CMD ["uvicorn", "portal.main:app", "--host", "0.0.0.0", "--port", "8100", "--proxy-headers"]
