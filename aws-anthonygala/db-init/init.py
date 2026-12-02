"""Carga avsa_db en RDS SQL Server y espera a que MongoDB (EC2) este sembrado."""
import os
import re
import time

import pymssql
from pymongo import MongoClient
from pymongo.errors import PyMongoError

DB = "avsa_db"
ATTEMPTS = 120
CONN = dict(server=os.environ["SQL_HOST"], port=int(os.environ.get("SQL_PORT", "1433")),
            user=os.environ["SQLSERVER_USER"], password=os.environ["SQLSERVER_PASSWORD"],
            autocommit=True, login_timeout=10)
EXPECTED = {"customer_orders_s4": 3, "agrochemical_applications": 2, "product_stock_movements": 3}


def connect(database):
    for attempt in range(ATTEMPTS):
        try:
            return pymssql.connect(database=database, **CONN)
        except pymssql.Error as error:
            print(f"[SQL] esperando {CONN['server']}:1433 ({attempt + 1}/{ATTEMPTS}): {str(error)[:120]}")
            time.sleep(5)
    raise SystemExit("[SQL] sin conexion a SQL Server")


def counts():
    cursor = connect(DB).cursor()
    result = {}
    for table in EXPECTED:
        cursor.execute(f"SELECT COUNT(*) FROM dbo.{table}")
        result[table] = cursor.fetchone()[0]
    return result


def seeded():
    try:
        return all(total >= EXPECTED[table] for table, total in counts().items())
    except pymssql.Error:
        return False


def init_sql():
    cursor = connect("master").cursor()
    cursor.execute("SELECT DB_ID(%s)", (DB,))
    if cursor.fetchone()[0] is not None:
        if seeded():
            print("[SQL] la base ya estaba cargada")
            return
        print("[SQL] carga incompleta: se recrea la base")
        cursor.execute(f"ALTER DATABASE [{DB}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
        cursor.execute(f"DROP DATABASE [{DB}]")
    cursor.execute(f"CREATE DATABASE [{DB}]")
    cursor = connect(DB).cursor()
    script = open("sqlserver.sql", encoding="utf-8-sig").read()
    # CREATE/DROP DATABASE y USE ya los resuelve este programa.
    skip = re.compile(r"^\s*(USE\s|CREATE\s+DATABASE\s|DROP\s+DATABASE\s)", re.I | re.M)
    for number, batch in enumerate(re.split(r"(?im)^\s*GO\s*$", script)):
        if batch.strip() and not skip.search(batch):
            try:
                cursor.execute(batch)
            except pymssql.Error as error:
                raise SystemExit(f"[SQL] fallo el lote {number}: {error}")
    print("[SQL] cargado:", counts())


def wait_mongo():
    for attempt in range(ATTEMPTS):
        try:
            database = MongoClient(os.environ["MONGODB_URI"], serverSelectionTimeoutMS=4000)["db_avsa"]
            # El marcador se escribe al final de la siembra en la EC2.
            if database.deploy_marker.find_one({"_id": "seed-ok"}):
                print("[MONGO] listo:", {n: database[n].count_documents({})
                                         for n in ("customers", "products", "agrochemicals")})
                return
        except PyMongoError as error:
            print(f"[MONGO] {str(error)[:100]}")
        print(f"[MONGO] esperando la siembra ({attempt + 1}/{ATTEMPTS})")
        time.sleep(5)
    raise SystemExit("[MONGO] no termino la siembra")


init_sql()
wait_mongo()
print("[OK] BASES DE DATOS LISTAS")
