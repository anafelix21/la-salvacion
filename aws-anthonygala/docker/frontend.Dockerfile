# Corrige los saltos CRLF que Windows pone en entrypoint.sh (el contenedor no arranca con ellos)
ARG BASE
FROM ${BASE}
RUN sed -i "s/\r$//" /entrypoint.sh /config.js.template /usr/share/nginx/html/config.js
