#!/bin/bash
set -uo pipefail
exec > >(tee -a /var/log/avsa-mongo.log) 2>&1
export DEBIAN_FRONTEND=noninteractive
echo 'DPkg::Lock::Timeout "600";' > /etc/apt/apt.conf.d/99avsa
until curl -fsSL https://www.mongodb.org/static/pgp/server-8.0.asc | gpg --batch --yes --dearmor -o /usr/share/keyrings/mongo.gpg; do sleep 5; done
echo "deb [ signed-by=/usr/share/keyrings/mongo.gpg ] https://repo.mongodb.org/apt/ubuntu noble/mongodb-org/8.0 multiverse" > /etc/apt/sources.list.d/mongodb-org.list
until apt-get update -y && apt-get install -y mongodb-org; do sleep 10; done
systemctl enable --now mongod
until mongosh --quiet --eval 'db.runCommand({ping:1}).ok'; do sleep 2; done
mongosh --quiet --eval "db.getSiblingDB('admin').createUser({user:'admin',pwd:'$MONGO_PASS',roles:['root']})"
printf 'security:\n  authorization: enabled\n' >> /etc/mongod.conf
sed -i 's/bindIp: 127.0.0.1/bindIp: 0.0.0.0/' /etc/mongod.conf
systemctl restart mongod
U="mongodb://admin:$MONGO_PASS@localhost:27017/?authSource=admin"
until mongosh "$U" --quiet --eval 'db.runCommand({ping:1}).ok'; do sleep 2; done
mongosh "mongodb://admin:$MONGO_PASS@localhost:27017/db_avsa?authSource=admin" --quiet /opt/avsa/seed.js && mongosh "$U" --quiet /opt/avsa/mongo-fix.js && echo "MONGODB LISTO"
