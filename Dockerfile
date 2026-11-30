FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PROOFBEFORE_DB=/data/proofbefore.sqlite3
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system --uid 10001 proofbefore \
    && mkdir /data && chown proofbefore /data
COPY app.py analysis_engine.py demo.py ./
COPY templates templates/
COPY static static/
COPY tests tests/
RUN chmod -R a+rX /app
USER proofbefore
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--threads", "4", "app:create_app()"]
