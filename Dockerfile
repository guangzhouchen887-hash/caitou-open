FROM python:3.12-slim
WORKDIR /app
COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt
COPY hosted.py index.html disclosed_roe_catalog.json ./
COPY program ./program
RUN useradd --create-home --uid 10001 caitou
USER caitou
ENV PORT=8046 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CAITOU_REAL_SAMPLE=1
EXPOSE 8046
CMD ["python", "-B", "hosted.py", "--serve"]
