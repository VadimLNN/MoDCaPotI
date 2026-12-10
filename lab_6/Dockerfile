FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY scrapy.cfg .
COPY bookparser ./bookparser
COPY tests ./tests

CMD ["python", "-m", "bookparser.runner"]
