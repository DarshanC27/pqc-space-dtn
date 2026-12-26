# One image for every role: the tests, the simulation, the pages and the live network.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
COPY requirements.txt /tmp/requirements.txt
# extra_ca is optional: a certificate file for computers whose web traffic passes through a filter. It is not kept.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then export PIP_CERT=/tmp/ca.pem; cat /etc/ssl/certs/ca-certificates.crt /run/secrets/extra_ca > /tmp/ca.pem; fi; \
    pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore --only-binary=:all: --require-hashes -r /tmp/requirements.txt \
    && rm -f /tmp/ca.pem
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/work HOME=/tmp
WORKDIR /work
