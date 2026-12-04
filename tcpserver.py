import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Optional


HOST = "127.0.0.1"
PORT = 8888
COOK_NAMES = ["Повар #1 (Гриль)", "Повар #2 (Сборка)"]


@dataclass
class CookState:
    cook_id: int
    name: str
    status: str = "idle"  
    order_number: Optional[int] = None
    item_name: Optional[str] = None
    unit_index: int = 0
    total_units: int = 0
    started_at: Optional[float] = None
    prep_seconds: float = 0.0

    def to_dict(self):
        return {
            "cookId": self.cook_id,
            "name": self.name,
            "status": self.status,
            "orderNumber": self.order_number,
            "itemName": self.item_name,
            "unitIndex": self.unit_index,
            "totalUnits": self.total_units,
            "startedAt": self.started_at,
            "prepSeconds": self.prep_seconds,
        }


@dataclass
class OrderRecord:
    order_id: str
    order_number: int
    items: list
    total_units: int
    completed_units: int = 0
    in_progress_units: int = 0
    status: str = "queued"  
    created_at: float = field(default_factory=time.time)
    ready_at: Optional[float] = None
    current_cooks: list = field(default_factory=list)
    completed_items: list = field(default_factory=list)

    def to_dict(self):
        return {
            "orderId": self.order_id,
            "orderNumber": self.order_number,
            "items": self.items,
            "totalUnits": self.total_units,
            "completedUnits": self.completed_units,
            "inProgressUnits": self.in_progress_units,
            "status": self.status,
            "createdAt": self.created_at,
            "readyAt": self.ready_at,
            "currentCooks": self.current_cooks,
            "completedItems": self.completed_items,
        }


@dataclass
class KitchenJob:
    order_id: str
    order_number: int
    item_name: str
    category: str
    prep_seconds: float
    order_total_prep: float
    unit_index: int
    total_units: int
    is_json_client: bool
    future: Optional[asyncio.Future] = None
    address: object = None


order_queue: asyncio.PriorityQueue[tuple[float, float, int, int, int, KitchenJob]] = asyncio.PriorityQueue()
cooks: list[CookState] = [CookState(cook_id=i + 1, name=name) for i, name in enumerate(COOK_NAMES)]
orders: dict[str, OrderRecord] = {}
connected_writers: set[asyncio.StreamWriter] = set()
order_counter = 100
job_seq = 0


def next_job_seq() -> int:
    global job_seq
    job_seq += 1
    return job_seq


def make_queue_item(job: KitchenJob) -> tuple[float, float, int, int, int, KitchenJob]:
    return (
        job.order_total_prep,
        job.prep_seconds,
        job.order_number,
        job.unit_index,
        next_job_seq(),
        job,
    )


def build_state_payload():
    queued_preview = []
    sorted_items = sorted(order_queue._queue, key=lambda entry: entry[:5])
    for entry in sorted_items[:20]:
        job = entry[5]
        queued_preview.append({
            "orderNumber": job.order_number,
            "itemName": job.item_name,
            "unitIndex": job.unit_index,
            "totalUnits": job.total_units,
            "orderTotalPrep": job.order_total_prep,
        })

    recent_orders = sorted(orders.values(), key=lambda o: o.created_at, reverse=True)[:30]
    return {
        "event": "kitchen_state",
        "cooks": [c.to_dict() for c in cooks],
        "queueLength": order_queue.qsize(),
        "queuedPreview": queued_preview,
        "orders": [o.to_dict() for o in recent_orders],
    }


async def send_json_line(writer: asyncio.StreamWriter, payload: dict):
    if writer.is_closing():
        return
    try:
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        writer.write(data)
        await writer.drain()
    except Exception:
        connected_writers.discard(writer)


async def broadcast_json(payload: dict):
    if not connected_writers:
        return
    dead = []
    raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    for writer in list(connected_writers):
        if writer.is_closing():
            dead.append(writer)
            continue
        try:
            writer.write(raw)
            await writer.drain()
        except Exception:
            dead.append(writer)
    for w in dead:
        connected_writers.discard(w)


async def cook_worker(cook: CookState):
    while True:
        _, _, _, _, _, job = await order_queue.get()
        record = orders.get(job.order_id)

        cook.status = "cooking"
        cook.order_number = job.order_number
        cook.item_name = job.item_name
        cook.unit_index = job.unit_index
        cook.total_units = job.total_units
        cook.started_at = time.time()
        cook.prep_seconds = job.prep_seconds

        if record:
            record.in_progress_units += 1
            if record.status == "queued":
                record.status = "cooking"
            if cook.name not in record.current_cooks:
                record.current_cooks.append(cook.name)

        print(
            f"[{cook.name}] Начал готовить #{job.order_number}: "
            f"{job.item_name} ({job.unit_index}/{job.total_units}) ~{job.prep_seconds:.1f}с"
        )

        await broadcast_json({
            "event": "unit_started",
            "orderId": job.order_id,
            "orderNumber": job.order_number,
            "itemName": job.item_name,
            "unitIndex": job.unit_index,
            "totalUnits": job.total_units,
            "cookId": cook.cook_id,
            "cookName": cook.name,
            "prepSeconds": job.prep_seconds,
        })
        await broadcast_json(build_state_payload())

        await asyncio.sleep(job.prep_seconds)

        cook.status = "idle"
        cook.order_number = None
        cook.item_name = None
        cook.unit_index = 0
        cook.total_units = 0
        cook.started_at = None
        cook.prep_seconds = 0.0

        order_ready_now = False
        if record:
            record.in_progress_units = max(0, record.in_progress_units - 1)
            record.completed_units += 1
            record.completed_items.append(job.item_name)
            # Clear cook name if no other unit from this order is on that cook
            still_on_cook = any(
                c.status == "cooking" and c.order_number == record.order_number and c.name == cook.name
                for c in cooks
            )
            if not still_on_cook and cook.name in record.current_cooks:
                record.current_cooks.remove(cook.name)

            if record.completed_units >= record.total_units:
                record.status = "ready"
                record.ready_at = time.time()
                record.current_cooks.clear()
                order_ready_now = True

        print(
            f"[{cook.name}] Готово #{job.order_number}: "
            f"{job.item_name} ({job.unit_index}/{job.total_units})"
        )

        if not job.is_json_client and job.future and not job.future.done():
            job.future.set_result(f"Готово: {job.item_name} (Заказ #{job.order_number}, {cook.name})\n")

        await broadcast_json({
            "event": "unit_done",
            "orderId": job.order_id,
            "orderNumber": job.order_number,
            "itemName": job.item_name,
            "unitIndex": job.unit_index,
            "totalUnits": job.total_units,
            "completedUnits": record.completed_units if record else job.unit_index,
            "cookId": cook.cook_id,
            "cookName": cook.name,
        })

        if order_ready_now and record:
            print(f"==> ЗАКАЗ #{record.order_number} ПОЛНОСТЬЮ ГОТОВ К ВЫДАЧЕ!")
            await broadcast_json({
                "event": "order_ready",
                "orderId": record.order_id,
                "orderNumber": record.order_number,
            })

        await broadcast_json(build_state_payload())
        order_queue.task_done()


def next_order_number() -> int:
    global order_counter
    order_counter += 1
    return order_counter


def default_prep_time(category: str, name: str) -> float:
    low = name.lower()
    if category == "drinks" or "кола" in low or "сок" in low or "кофе" in low or "чай" in low or "шейк" in low or "коктейль" in low:
        return 4.5
    if category == "desserts" or "пирожок" in low or "морожен" in low or "макфлурри" in low:
        return 6.0
    if category == "snacks" or "картоф" in low or "наггет" in low or "крыл" in low:
        return 8.0
    return 12.0


async def enqueue_json_order(payload: dict, writer: asyncio.StreamWriter, address):
    order_id = str(payload.get("orderId") or f"ord-{int(time.time() * 1000)}")
    items = payload.get("items") or []
    if not items:
        await send_json_line(writer, {"event": "error", "message": "Пустой заказ"})
        return

    expanded_units: list[tuple[str, str, float]] = []
    summary_items = []
    for item in items:
        name = str(item.get("name", "Бургер")).strip()
        qty = max(1, int(item.get("qty", 1)))
        category = str(item.get("category", "burgers"))
        prep = float(item.get("prepSeconds") or default_prep_time(category, name))
        summary_items.append({"name": name, "qty": qty, "category": category, "price": item.get("price", 0)})
        for _ in range(qty):
            expanded_units.append((name, category, prep))

    order_num = next_order_number()
    total_units = len(expanded_units)
    order_total_prep = round(sum(prep for _, _, prep in expanded_units), 2)
    record = OrderRecord(
        order_id=order_id,
        order_number=order_num,
        items=summary_items,
        total_units=total_units,
    )
    orders[order_id] = record

    print(
        f"{address} оформил заказ #{order_num} ({total_units} поз., "
        f"сложность {order_total_prep:.1f}с) -> в приоритетную очередь кухни"
    )

    for idx, (item_name, category, prep) in enumerate(expanded_units, start=1):
        await order_queue.put(
            make_queue_item(
                KitchenJob(
                    order_id=order_id,
                    order_number=order_num,
                    item_name=item_name,
                    category=category,
                    prep_seconds=prep,
                    order_total_prep=order_total_prep,
                    unit_index=idx,
                    total_units=total_units,
                    is_json_client=True,
                    address=address,
                )
            )
        )

    await send_json_line(writer, {
        "event": "order_accepted",
        "orderId": order_id,
        "orderNumber": order_num,
        "totalUnits": total_units,
        "queueLength": order_queue.qsize(),
    })
    await broadcast_json(build_state_payload())


async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    address = writer.get_extra_info("peername")
    print(f"Подключился {address}")
    is_json_client = False

    async def send_when_ready(future: asyncio.Future):
        try:
            result = await future
            if not writer.is_closing():
                writer.write(result.encode("utf-8"))
                await writer.drain()
        except Exception:
            pass

    try:
        while True:
            data = await reader.readline()
            if not data:
                break

            message = data.decode("utf-8", errors="replace").strip()
            if not message:
                continue

            if message.startswith("{"):
                if not is_json_client:
                    is_json_client = True
                    connected_writers.add(writer)
                try:
                    payload = json.loads(message)
                except json.JSONDecodeError:
                    await send_json_line(writer, {"event": "error", "message": "Некорректный JSON"})
                    continue

                msg_type = payload.get("type")
                if msg_type == "get_state":
                    await send_json_line(writer, build_state_payload())
                elif msg_type == "order":
                    await enqueue_json_order(payload, writer, address)
                else:
                    await send_json_line(writer, {"event": "error", "message": f"Неизвестный тип: {msg_type}"})
            else:
                # Classic plain-text TCP client support (e.g. tcpclient.py)
                order_num = next_order_number()
                order_id = f"tcp-{order_num}-{int(time.time() * 1000)}"
                record = OrderRecord(
                    order_id=order_id,
                    order_number=order_num,
                    items=[{"name": message, "qty": 1, "category": "burgers", "price": 0}],
                    total_units=1,
                )
                orders[order_id] = record

                prep = default_prep_time("burgers", message)
                print(f"{address} заказал: {message} (Заказ #{order_num}, сложность {prep:.1f}с, встал в очередь)")
                fut = asyncio.get_running_loop().create_future()
                await order_queue.put(
                    make_queue_item(
                        KitchenJob(
                            order_id=order_id,
                            order_number=order_num,
                            item_name=message,
                            category="burgers",
                            prep_seconds=prep,
                            order_total_prep=prep,
                            unit_index=1,
                            total_units=1,
                            is_json_client=False,
                            future=fut,
                            address=address,
                        )
                    )
                )
                await broadcast_json(build_state_payload())
                asyncio.create_task(send_when_ready(fut))

    except (ConnectionResetError, BrokenPipeError):
        pass
    finally:
        connected_writers.discard(writer)
        if not writer.is_closing():
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
        print(f"{address} отключился")


async def main():
    for cook in cooks:
        asyncio.create_task(cook_worker(cook))

    server = await asyncio.start_server(handle_client, HOST, PORT)
    print(f"Макдак TCP-сервер открыт на {HOST}:{PORT}. На кухне работает поваров: {len(cooks)}")

    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
