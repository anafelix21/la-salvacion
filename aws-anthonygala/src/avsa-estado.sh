#!/bin/bash
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
N=anthonygala-08
echo "######## 1. NODOS CON LABELS"; kubectl get nodes --show-labels
echo; echo "######## 2. ROL Y TAINT DE CADA NODO"
kubectl get nodes -o custom-columns='NODO:.metadata.name,ROL:.metadata.labels.role,TAINT:.spec.taints[0].key,VALOR:.spec.taints[0].value,EFECTO:.spec.taints[0].effect'
echo; echo "######## 3. PODS Y SU NODO"; kubectl get pods -n $N -o wide
echo; echo "######## 4. SERVICIOS"; kubectl get svc -n $N
echo; echo "######## 5. TARGETS DE PROMETHEUS"
curl -s localhost:30090/api/v1/targets | python3 -c 'import json,sys
for t in json.load(sys.stdin)["data"]["activeTargets"]: print("%-5s %-22s %s" % (t["health"].upper(), t["labels"]["job"], t["labels"].get("node", t["scrapeUrl"])))' | sort
echo; echo "######## 6. SALUD DE LAS BD (SQL SERVER 1433 / MONGODB 27017)"; curl -s localhost:30001/actuator/health; echo; curl -s localhost:30002/health; echo
echo; echo "######## 7. LEVANTAMIENTO"; tail -n 3 /var/log/avsa-bootstrap.log
