#!/bin/bash
set -uo pipefail
exec > >(tee -a /var/log/avsa-bootstrap.log) 2>&1
export DEBIAN_FRONTEND=noninteractive
step() { echo "=== $(date +%T) $* ==="; }
render() { sed -e "s|@@DOCKER_USER@@|$DOCKER_USER|g; s|@@TAG@@|$TAG|g; s|@@SQL_PASS@@|$SQL_PASS|g; s|@@MONGO_PASS@@|$MONGO_PASS|g; s|@@MONGO_IP@@|$MONGO_IP|g; s|@@SQL_HOST@@|${SQL_HOST:-}|g"; }
proxy() { # nombre puerto destino: reenvio para Compass/SSMS; las BD siguen aceptando solo al cluster
  printf '[Socket]
ListenStream=0.0.0.0:%s
[Install]
WantedBy=sockets.target
' "$2" > "/etc/systemd/system/avsa-$1.socket"
  printf '[Unit]
Requires=avsa-%s.socket
[Service]
ExecStart=/usr/lib/systemd/systemd-socket-proxyd %s
' "$1" "$3" > "/etc/systemd/system/avsa-$1.service"
  systemctl daemon-reload && systemctl enable --now "avsa-$1.socket"
}
cd /opt/avsa
NS=anthonygala-08
proxy mongo 27017 "$MONGO_IP:27017"
ln -sfn /opt/avsa/rendered /home/ubuntu/k8s-manifests
install -m 755 avsa-*.sh /usr/local/bin/ && for f in /usr/local/bin/avsa-*.sh; do mv "$f" "${f%.sh}"; done

step "1/5 K3s control-plane"
until curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="$K3S_VERSION" K3S_TOKEN="$K3S_TOKEN" sh -s - server --node-name k8s-master --write-kubeconfig-mode 644 --disable traefik --disable servicelb; do sleep 5; done
until kubectl get nodes >/dev/null 2>&1; do sleep 2; done
echo 'export KUBECONFIG=/etc/rancher/k3s/k3s.yaml' > /etc/profile.d/k3s.sh

step "2/5 Manifiestos: frontend y observabilidad arrancan ya; be y ba esperan las BD"
mkdir -p rendered
for f in k8s/0[123]*.yaml; do render < "$f" > "rendered/$(basename "$f")"; done
chmod 755 rendered; chmod 644 rendered/*
until kubectl apply -f rendered/; do sleep 3; done

kubectl -n $NS rollout status deploy/kafka --timeout=10m
for t in pedido-creado movimiento-stock; do
  kubectl -n $NS exec deploy/kafka -c kafka -- /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists --topic $t --partitions 3 --replication-factor 1
done

step "3/5 Esperando el endpoint de RDS"
echo 'DPkg::Lock::Timeout "600";' > /etc/apt/apt.conf.d/99avsa
( until apt-get update -y && apt-get install -y python3-boto3; do sleep 10; done ) >/dev/null 2>&1
while [ ! -s /opt/avsa/sql_host ]; do
  python3 - "$RDS_ID" "$REGION" > /tmp/h <<'PY' && mv /tmp/h /opt/avsa/sql_host
import sys, boto3
d = boto3.client("rds", region_name=sys.argv[2]).describe_db_instances(DBInstanceIdentifier=sys.argv[1])["DBInstances"][0]
if not d.get("Endpoint"):
    sys.exit(1)
print(d["Endpoint"]["Address"])
PY
  [ -s /opt/avsa/sql_host ] || { echo "$(date +%T) RDS aun creandose (si es error de permisos: sudo avsa-rds ENDPOINT)"; sleep 10; }
done
SQL_HOST=$(tr -d '[:space:]' < /opt/avsa/sql_host)

proxy sql 1433 "$SQL_HOST:1433"

step "4/5 Cargando bases de datos ($SQL_HOST)"
render < k8s/04-db-init-job.yaml > rendered/04-db-init-job.yaml
until kubectl -n $NS wait --for=condition=complete job/db-init --timeout=15m 2>/dev/null; do
  kubectl -n $NS delete job db-init --ignore-not-found
  kubectl apply -f rendered/04-db-init-job.yaml; sleep 2
done
kubectl -n $NS logs job/db-init --tail=5

step "5/5 Liberando be y ba"
kubectl -n $NS create configmap avsa-db --from-literal=SQLSERVER_HOST="$SQL_HOST" --from-literal=R2DBC_URL="r2dbc:sqlserver://$SQL_HOST:1433/avsa_db?trustServerCertificate=true&preferCursoredExecution=false" --dry-run=client -o yaml | tee rendered/05-avsa-db.yaml | kubectl apply -f -
for d in frontend kafka prometheus grafana backend-transaccional backend-analitico; do kubectl -n $NS rollout status deploy/$d --timeout=10m; done
step "LEVANTAMIENTO COMPLETO en $(( $(cut -d. -f1 /proc/uptime) / 60 )) min desde el arranque del master"
