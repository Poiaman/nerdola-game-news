FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv
RUN pip install requests==2.32.3 apscheduler==3.11.0 tzdata anthropic
COPY app ./app
CMD ["python", "-m", "app.main"]
