#!/bin/bash
# Demo en vivo: pedido real en Spring -> Kafka -> Backend analitico
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
N=anthonygala-08
A=http://localhost:30001
id() { python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["id"])'; }
CLI=$(curl -s $A/v1/api/customer | id); PRO=$(curl -s $A/api/productos | id)
echo ">>> 1. Pedido con cabecera y detalle (cliente y producto vienen de MongoDB)"
curl -s -X POST $A/v1/api/customer-orders -H 'Content-Type: application/json' -d "{\"customerId\":\"$CLI\",\"estimatedDeliveryDate\":\"$(date -d '+7 days' +%d/%m/%Y)\",\"remarks\":\"Demo Anthony Gala\",\"details\":[{\"productId\":\"$PRO\",\"quantity\":1}]}"; echo
sleep 5
echo; echo ">>> 2. PRODUCTOR (Spring, nodo k8s-node-backend1)"
kubectl -n $N logs deploy/backend-transaccional --tail=400 | grep 'Publicado topic' | tail -3
echo; echo ">>> 3. CONSUMIDOR (analitico, nodo k8s-node-backend2)"
kubectl -n $N logs deploy/backend-analitico --tail=200 | grep -E 'Kafka (\[|guardado)' | tail -3
echo; echo ">>> 4. MENSAJE EN EL TOPICO (nodo k8s-node-observability)"
kubectl -n $N exec deploy/kafka -c kafka -- /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:9092 --topic pedido-creado --from-beginning --timeout-ms 8000 2>/dev/null | tail -2
echo; echo ">>> 5. GRUPO CONSUMIDOR (LAG 0 = todo procesado)"
kubectl -n $N exec deploy/kafka -c kafka -- /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9092 --describe --group avsa-analitico-group 2>/dev/null
