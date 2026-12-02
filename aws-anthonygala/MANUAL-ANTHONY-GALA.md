# Manual de levantamiento — Anthony Gala (AVSA, T08)

Un solo stack de CloudFormation crea todo. No se instala nada a mano en las instancias.

| Nombre | Valor |
|---|---|
| Stack | `anthonygala` |
| Namespace | `anthonygala-08` |
| Docker Hub | `anthonygala` |
| Imágenes (tag `2.0`) | `avsa-backend`, `avsa-analytics`, `avsa-frontend`, `avsa-db-init` |
| RDS | `anthonygala-sqlserver` |
| Bases | SQL Server `avsa_db` · MongoDB `db_avsa` |

## 1. Qué se levanta

| Nodo / recurso | Tipo | IP privada | Contenido | Puerto |
|---|---|---|---|---|
| `k8s-node-frontend` (1) | t3.small | 10.40.1.11 | React + TypeScript (Nginx) | 30000 |
| `k8s-node-backend1` (2) | t3.medium | 10.40.1.12 | Spring Boot, **productor** Kafka | 30001 |
| `k8s-node-backend2` (3) | t3.small | 10.40.1.13 | Analítico Python, **consumidor** Kafka | 30002 |
| `k8s-node-observability` (4) | t3.large | 10.40.1.14 | Kafka, Prometheus, Grafana | 30090, 30300 |
| `k8s-master` | t3.medium | 10.40.1.10 | Control-plane K3s | — |
| `ec2-mongodb` (fuera del clúster) | t3.small | 10.40.1.20 | MongoDB 8 | 27017, solo clúster |
| `anthonygala-sqlserver` | RDS db.t3.small | privada | SQL Server Express | 1433, solo clúster |

Servicios AWS: **VPC, EC2, RDS y EBS**.

```
Web → Spring Boot → SQL Server / MongoDB
          │ publica: pedido-creado, movimiento-stock
          ▼
        Kafka (nodo 4) → Analítico (avsa-analitico-group) → MongoDB (business_events)
```

## 2. Antes: subir las imágenes (una sola vez)

Las que hay hoy en Docker Hub (`1.0`, 23 de noviembre) son anteriores a este código. Con Docker Desktop abierto, desde la raíz del repo:

```powershell
docker login -u anthonygala
```
```powershell
.\aws-anthonygala\subir-imagenes.ps1
```

En hub.docker.com verifica que los 4 repositorios sean **públicos** con tag `2.0`. Usa siempre el script: corrige `entrypoint.sh`, que en Windows queda con CRLF e impide que el frontend arranque.

## 3. Levantamiento

1. AWS Academy → **Start Lab** → círculo verde → **AWS**. Región **N. Virginia (us-east-1)**.
2. CloudFormation → **Create stack** → *With new resources* → **Upload a template file** → `aws-anthonygala/cloudformation.yaml` → Next.
3. Nombre: `anthonygala`. **Deja todos los parámetros por defecto.**
4. Next → *Stack failure options*: **Preserve successfully provisioned resources** → Next → **Submit**.
5. Con `CREATE_COMPLETE` abre **Outputs** y espera de 1 a 3 minutos.

Tiempo estimado: 15–20 min (lo decide RDS). Mientras RDS termina, los pods de los backends muestran `CreateContainerConfigError`: **es normal**.

Avance: EC2 → `k8s-master` → **Connect** → EC2 Instance Connect → usuario `ubuntu`:
```bash
tail -f /var/log/avsa-bootstrap.log
```
Termina con `LEVANTAMIENTO COMPLETO`.

## 4. Accesos (todo sale en Outputs)

| Qué | Output | Usuario | Clave |
|---|---|---|---|
| Web | `Frontend` | `admin` | `admin123` |
| Swagger Spring | `SwaggerBackend1` | — | — |
| Swagger analítico | `SwaggerBackend2` | — | — |
| Prometheus | `PrometheusTargets` | — | — |
| Grafana (se ve sin entrar) | `Grafana` | `admin` | `SsmsClave` |
| SSMS | `SsmsServidor` | `SsmsLogin` | `SsmsClave` |
| MongoDB Compass | `CompassUri` (pegar tal cual) | incluido | incluida |

- **SSMS:** SQL Server Authentication y **Trust server certificate**. Base `avsa_db`.
- **Compass:** base `db_avsa`, colecciones `customers`, `products`, `agrochemicals` y `business_events` (eventos de Kafka).
- **Grafana:** el dashboard de AVSA abre solo. Elige *Last 15 minutes* y refresco *5s*. No pide cambiar la clave.
- Compass y SSMS entran por el `k8s-master`; RDS y MongoDB solo aceptan al clúster. El master acepta cualquier red: usa solo datos de demo, no publiques las claves y borra el stack al terminar.

## 5. Evidencias por criterio

### 5.1 TCC: 4 servicios y costo mensual (2 pts)
https://calculator.aws → **Create estimate** → US East (N. Virginia), 730 h, **On-Demand**:

| Servicio | Qué poner | USD/mes |
|---|---|---|
| EC2 | 3 × t3.small Linux | 45.55 |
| EC2 | 2 × t3.medium Linux | 60.74 |
| EC2 | 1 × t3.large Linux | 60.74 |
| EBS | 130 GB gp3 | 10.40 |
| RDS SQL Server Express | db.t3.small, Single-AZ, 20 GB gp2 | 34.42 |
| VPC | 6 IPv4 públicas | 21.90 |
| **Total estimado** | | **233.75** |

El valor oficial es el de la calculadora; guarda el link con **Share**.

### 5.2 CODER (1.5 pts)
Depende de Anthony: 2 repositorios al 100% = 0.5, 3 = 1.0, 4 = 1.5.

### 5.3 Persistencia políglota (2 pts), desde la web
1. **Maestro → MongoDB:** registra un cliente o producto. En Compass: `customers` o `products` → refresca.
2. **Transacción → SQL Server:** registra un pedido con ese cliente y producto. En SSMS:
```sql
SELECT TOP 1 * FROM customer_orders_s4 ORDER BY id DESC;
SELECT TOP 5 * FROM customer_order_details_s4 ORDER BY id DESC;
```
3. `customer_id` y `product_id` son los `_id` de MongoDB, y el stock del producto baja en `products`.
4. **Valida:** un cliente inexistente da 404 (bloque 5.4).

Los scripts se ejecutan solos (`01-create-full-schema.sql` y `seed-mongodb-s4.js`). Los 3 pedidos de ejemplo usan `CUST001`…, que **no existen** en MongoDB: para la demo usa un pedido nuevo.

### 5.4 TSE: transacciones en Swagger (1 + 1 pts)
Copia los `id` reales con `GET /v1/api/customer`, `GET /api/productos` y `GET /v1/api/agrochemicals`. **Las fechas van `dd/MM/yyyy`**; con `2026-12-20` responde 400 (los JSON de demo del repo usan ese formato).

`POST /v1/api/customer-orders`
```json
{"customerId":"ID_CLIENTE","estimatedDeliveryDate":"20/12/2026","remarks":"Anthony Gala","details":[{"productId":"ID_PRODUCTO_1","quantity":2},{"productId":"ID_PRODUCTO_2","quantity":1}]}
```
`POST /v1/api/agrochemical-applications`
```json
{"fieldName":"Campo Norte","areaHectares":2,"applicationDate":"20/12/2026","responsible":"Anthony Gala","temperatureCelsius":25,"humidityPercentage":60,"windConditions":"LIGHT","details":[{"agrochemicalId":"ID_AGROQUIMICO","appliedDose":0.4,"unitMeasure":"L/ha","treatedAreaHectares":2}]}
```
`POST /v1/api/stock-movements/in`
```json
{"productId":"ID_PRODUCTO_1","movementType":"IN","quantity":5,"reason":"PURCHASE","warehouse":"Central","responsible":"Anthony Gala"}
```
Listar: `GET` de `/v1/api/customer-orders` y `/v1/api/agrochemical-applications` (traen `details`). Error: `customerId` = `NO-EXISTE` → 404.

### 5.5 TSE: importar (0.5) y exportar (1)
- `POST .../import/csv` con los archivos de `ASE251S4_T08-be/src/main/resources/samples/` (12 filas): `customers`, `products`, `agrochemicals` → `"imported":12,"failed":0`.
- **Importa una sola vez:** no detecta repetidos y duplica los registros.
- `GET .../export/pdf` y `/export/excel` en `/v1/api/customer`, `/api/productos` y `/v1/api/agrochemicals`.

### 5.6 Móvil (3.5 pts)
Corre en la PC y usa los backends de AWS.
1. En `ASE251S4_T08_mo` crea `.env` con los outputs `MovilApiUrl` y `MovilAuthUrl` (una línea cada uno).
2. Desde la raíz del repo:
```powershell
cd ASE251S4_T08_mo
```
```powershell
npm install
```
```powershell
npx expo start --port 8082 --clear
```
3. Escanea el QR con Expo Go (celular y PC en la misma red), o pulsa `w` para navegador.

| Criterio | Dónde |
|---|---|
| Login | `admin` / `admin123` |
| CRUD | Agroquímicos, Clientes, Productos |
| Reportes | Pestaña Reportes: PDF, Excel, CSV |
| Avanzada | Notificaciones de vencimiento SENASA (solo en celular). No hay GPS ni QR |

### 5.7 Innovación: parámetros dinámicos (0.5)
En `SwaggerBackend2`, ejecuta sin filtro y luego con filtro. Todos estos cambian el resultado:

| Endpoint `/api/v1/analytics` + | Filtro |
|---|---|
| `/agroquimicos/aplicaciones-periodo` | `startDate=2024-09-21`, `endDate=2024-09-21` |
| `/agroquimicos/aplicaciones-periodo` | `status=COMPLETED` |
| `/agroquimicos/mas-utilizados-campo` | `campoNombre=Sur` |
| `/agroquimicos/ranking-fabricantes` | `category=HERBICIDE` |
| `/productos/resumen-category` | `category=Frutas` |
| `/clientes/por-country` | `country=Alemania` |
| `/inventario/movimientos-valorados` | `tipoMovimiento=OUT` |

Coincide con la base (primer filtro: `APP-2024-002`, costo 320.00):
```sql
SELECT application_number, field_name, total_cost FROM agrochemical_applications WHERE application_date = '2024-09-21';
```
`category=XX` en `/agroquimicos/por-category` → 400.

### 5.8 Innovación: dashboards (1 + 1)
Web → `/dashboard` (general), `/dashboard/agrochemicals`, `/dashboard/clients`, `/dashboard/products`. F12 → **Network** muestra las llamadas a `/api/v1/analytics/...`. Ten al lado el Figma.

### 5.9 Orquestadores: Kafka, Prometheus y Grafana (1.5 pts)
En el `k8s-master` (EC2 Instance Connect):
```bash
avsa-demo
```
Crea un pedido real y muestra productor, consumidor, mensaje y LAG 0. Ejecútalo con Grafana abierto. En Compass, refresca `business_events`: aparece el pedido recién consumido. En Prometheus todos los targets deben estar **UP**.

### 5.10 Orquestadores: aislamiento y red (2 pts)
```bash
avsa-estado
```
```bash
kubectl get nodes --show-labels
```
```bash
kubectl get pods -n anthonygala-08 -o wide
```
- Cada nodo tiene label y taint `role=...:NoSchedule`; solo su pod lo tolera. `node-exporter` corre en todos porque mide cada nodo.
- Consola: VPC, EC2, RDS y EBS (EC2 → Volumes).
- EC2 → **Security Groups**: `anthonygala-rds-sg` (1433) y `anthonygala-mongodb-sg` (27017) aceptan solo a `anthonygala-cluster-sg`.

## 6. Al terminar
CloudFormation → `anthonygala` → **Delete**. Borra también las bases, sin copia.

## 7. Fallas del código que pueden costar puntos

1. **Flask:** la rúbrica pide Python + Flask + Pandas y el analítico usa **FastAPI** y no importa Pandas en ningún archivo de `app/`. Consúltalo con el docente.
2. **GPS/QR:** no hay; la función avanzada son notificaciones y quizá no baste para 1 por integrante.

## 8. Problemas frecuentes

| Síntoma | Qué hacer |
|---|---|
| `ImagePullBackOff` | Falta subir las imágenes o son privadas (bloque 2) |
| La web no abre | Usa `http://`, no `https://`, y espera a `LEVANTAMIENTO COMPLETO` |
| Log repite error de permisos de RDS | `sudo avsa-rds ENDPOINT` (output `RdsEndpoint`) |
| Fallan llamadas desde el móvil | Revisa `.env` y reinicia Expo con `--clear` |
| Cambiaron las IP | El lab se apagó: usa las nuevas o levanta de nuevo |
