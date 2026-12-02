#!/bin/bash
# Respaldo: entrega el endpoint de RDS a mano si el rol IAM no puede consultarlo.
[ -n "${1:-}" ] || { echo "Uso: sudo avsa-rds ENDPOINT_RDS"; exit 1; }
echo "${1%%:*}" > /opt/avsa/sql_host && echo "Endpoint guardado; el levantamiento continua solo."
