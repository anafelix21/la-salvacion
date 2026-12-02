FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir pymssql==2.3.4 pymongo==4.8.0
WORKDIR /app
COPY sqlserver.sql init.py ./
USER nobody
CMD ["python", "init.py"]
