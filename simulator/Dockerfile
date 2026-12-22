FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir fastapi==0.140.0 uvicorn==0.54.0 'psycopg[binary]==3.2.6'
COPY app.py index.html ./
USER 65534
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8080","--no-access-log","--limit-concurrency","24"]
