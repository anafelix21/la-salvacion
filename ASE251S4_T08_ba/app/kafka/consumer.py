"""
Consumidor Kafka para el backend analitico AVSA.

Escucha los topics:
  - pedido-creado    : eventos de nuevos pedidos del backend Spring Boot
  - movimiento-stock : eventos de movimientos de inventario

Consumer group fijo "avsa-analitico-group": Kafka asigna 1 particion
por replica activa del pod. Con 3 particiones y maxReplicas=3 (HPA),
cada replica procesa exactamente 1 particion.

Dependencia: aiokafka>=0.11.0
"""

import asyncio
import json
import logging
from datetime import datetime, timezone

from aiokafka import AIOKafkaConsumer
from aiokafka.errors import KafkaConnectionError

from app.config.settings import settings
from app.database.connection import get_database

logger = logging.getLogger(__name__)

# Referencia global al consumer para poder cerrarlo en el lifespan
_consumer: AIOKafkaConsumer | None = None
_consumer_task: asyncio.Task | None = None

TOPICS = ["pedido-creado", "movimiento-stock"]
EVENTS_COLLECTION = "business_events"


async def _process_pedido_creado(msg: dict) -> None:
    """Procesa un evento de pedido creado.

    En produccion aqui iria logica de actualizacion de cache,
    recalculo de analytics o notificacion a otro servicio.
    """
    order_number = msg.get("orderNumber", "desconocido")
    total = msg.get("total", 0)
    logger.info(
        "Kafka [pedido-creado] order=%s total=%.2f",
        order_number,
        float(total),
    )


async def _process_movimiento_stock(msg: dict) -> None:
    """Procesa un evento de movimiento de stock."""
    movement_number = msg.get("movementNumber", "desconocido")
    movement_type = msg.get("movementType", "?")
    quantity = msg.get("quantity", 0)
    logger.info(
        "Kafka [movimiento-stock] movement=%s type=%s qty=%d",
        movement_number,
        movement_type,
        quantity,
    )


HANDLERS = {
    "pedido-creado": _process_pedido_creado,
    "movimiento-stock": _process_movimiento_stock,
}


def _build_consumer() -> AIOKafkaConsumer:
    """Construye y retorna una instancia configurada de AIOKafkaConsumer."""
    return AIOKafkaConsumer(
        *TOPICS,
        bootstrap_servers=settings.KAFKA_BOOTSTRAP,
        group_id=settings.KAFKA_CONSUMER_GROUP,
        auto_offset_reset="earliest",
        enable_auto_commit=True,
        value_deserializer=lambda raw: json.loads(raw.decode("utf-8")),
        session_timeout_ms=30_000,
        heartbeat_interval_ms=10_000,
    )


async def _connect_with_retries(consumer: AIOKafkaConsumer) -> bool:
    """Intenta conectar el consumer con hasta 5 reintentos.

    Returns:
        True si la conexion fue exitosa, False si agoto los intentos.
    """
    for attempt in range(1, 6):
        try:
            await consumer.start()
            logger.info("Kafka consumer conectado (intento %d)", attempt)
            return True
        except KafkaConnectionError as exc:
            logger.warning("Kafka no disponible (intento %d/5): %s", attempt, exc)
            if attempt == 5:
                logger.error("No se pudo conectar a Kafka tras 5 intentos. Consumer desactivado.")
                return False
            await asyncio.sleep(5 * attempt)
    return False


async def _store_event(record) -> None:
    """Guarda el evento en MongoDB; un evento reentregado no se duplica."""
    key = record.key.decode("utf-8") if record.key else f"{record.partition}-{record.offset}"
    event = {
        "topic": record.topic,
        "key": key,
        "partition": record.partition,
        "offset": record.offset,
        "payload": record.value,
        "processedAt": datetime.now(timezone.utc),
    }
    event_id = f"{record.topic}:{key}"
    await get_database()[EVENTS_COLLECTION].replace_one({"_id": event_id}, event, upsert=True)
    logger.info("Kafka guardado en MongoDB: %s", event_id)


async def _dispatch_records(consumer: AIOKafkaConsumer) -> None:
    """Escucha el consumer y despacha cada record al handler correspondiente."""
    async for record in consumer:
        handler = HANDLERS.get(record.topic)
        if handler:
            try:
                await handler(record.value)
                await _store_event(record)
            except Exception as exc:  # noqa: BLE001
                logger.error("Error procesando mensaje de %s: %s", record.topic, exc)


async def _consume_loop() -> None:
    """Bucle principal de consumo. Se ejecuta como tarea asyncio."""
    global _consumer  # noqa: PLW0603

    logger.info("Kafka consumer iniciando. bootstrap=%s group=%s topics=%s",
                settings.KAFKA_BOOTSTRAP, settings.KAFKA_CONSUMER_GROUP, TOPICS)

    _consumer = _build_consumer()
    if not await _connect_with_retries(_consumer):
        _consumer = None
        return

    try:
        await _dispatch_records(_consumer)
    except asyncio.CancelledError:
        logger.info("Kafka consumer detenido por shutdown")
    finally:
        if _consumer:
            await _consumer.stop()
            logger.info("Kafka consumer cerrado")


async def start_kafka_consumer() -> None:
    """Inicia el consumer como tarea asyncio en segundo plano.

    Llamar desde el lifespan de FastAPI en startup.
    Si KAFKA_BOOTSTRAP no esta definido, el consumer no se inicia
    para no bloquear el arranque en entornos sin Kafka.
    """
    global _consumer_task  # noqa: PLW0603

    if not settings.KAFKA_BOOTSTRAP or settings.KAFKA_BOOTSTRAP == "disabled":
        logger.info("KAFKA_BOOTSTRAP no definido. Consumer Kafka desactivado.")
        return

    _consumer_task = asyncio.create_task(_consume_loop(), name="kafka-consumer")
    logger.info("Tarea kafka-consumer iniciada")


async def stop_kafka_consumer() -> None:
    """Cancela la tarea del consumer y espera que termine limpiamente.

    Llamar desde el lifespan de FastAPI en shutdown.
    """
    global _consumer_task  # noqa: PLW0603

    if _consumer_task and not _consumer_task.done():
        _consumer_task.cancel()
        try:
            await asyncio.wait_for(_consumer_task, timeout=10)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            pass
    _consumer_task = None
