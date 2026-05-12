ARG BUILD_ARCH
ARG BUILD_VERSION

FROM ghcr.io/home-assistant/base:latest

ARG BUILD_ARCH
ARG BUILD_VERSION

LABEL \
  io.hass.version="${BUILD_VERSION}" \
  io.hass.type="app" \
  io.hass.arch="${BUILD_ARCH}"

RUN apk add --no-cache python3 py3-pip tzdata

COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

ENV PATH="/opt/venv/bin:${PATH}"

WORKDIR /opt/ha-history

COPY ha_history /opt/ha-history/ha_history
COPY export_history.py /opt/ha-history/export_history.py
COPY suggest_automations.py /opt/ha-history/suggest_automations.py
COPY run.sh /run.sh

RUN chmod a+x /run.sh

CMD ["/run.sh"]
