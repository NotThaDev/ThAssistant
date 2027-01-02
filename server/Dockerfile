FROM node:24-alpine AS web

WORKDIR /web

COPY web/package.json web/package-lock.json ./
RUN npm ci

COPY web .
RUN npm test && npm run build

FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 HF_HOME=/models/hf
# Inside the container Docker decides who reaches port 8000.
ENV MAIN_HOST=0.0.0.0

WORKDIR /srv

# Gets the HTTPS certificate.
COPY --from=goacme/lego:v5.10.3@sha256:0fa29493509862be957ae838f71b1694dc62f57bd39deedad339b9d62d43bbf3 /lego /usr/local/bin/lego

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home --uid 1000 tha && mkdir /models /certs && chown tha:tha /models /certs

COPY app app
COPY client client
COPY tests tests
COPY --from=web /web/dist web
COPY pytest.ini .

USER tha

CMD ["python", "-m", "app.serve"]
