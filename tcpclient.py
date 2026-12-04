import asyncio
import base64
import hashlib
import json
import struct
import sys

TCP_HOST = "127.0.0.1"
TCP_PORT = 8888
WS_HOST = "127.0.0.1"
WS_PORT = 8765
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"



def build_ws_frame(payload: bytes, opcode: int = 0x1) -> bytes:
    header = bytearray([0x80 | opcode])
    length = len(payload)
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack(">H", length))
    else:
        header.append(127)
        header.extend(struct.pack(">Q", length))
    return bytes(header) + payload


async def read_ws_message(reader: asyncio.StreamReader):
    chunks = bytearray()
    message_opcode = None

    while True:
        header = await reader.readexactly(2)
        b0, b1 = header[0], header[1]
        fin = (b0 & 0x80) != 0
        opcode = b0 & 0x0F
        masked = (b1 & 0x80) != 0
        length = b1 & 0x7F

        if length == 126:
            length = struct.unpack(">H", await reader.readexactly(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", await reader.readexactly(8))[0]

        mask_key = await reader.readexactly(4) if masked else None
        payload = await reader.readexactly(length)
        if masked and mask_key:
            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))

        if opcode == 0x8:  
            return None, 0x8
        if opcode == 0x9:  
            return payload, 0x9
        if opcode == 0xA:  
            continue

        if opcode != 0x0:
            message_opcode = opcode
        chunks.extend(payload)

        if fin:
            return bytes(chunks), (message_opcode or 0x1)


class TcpWebSocketBridge:
    def __init__(self):
        self.ws_clients: set[asyncio.StreamWriter] = set()
        self.tcp_reader: asyncio.StreamReader | None = None
        self.tcp_writer: asyncio.StreamWriter | None = None
        self.tcp_connected = False
        self.last_kitchen_state: str | None = None

    async def send_ws_text(self, writer: asyncio.StreamWriter, text: str):
        if writer.is_closing():
            return
        try:
            writer.write(build_ws_frame(text.encode("utf-8"), opcode=0x1))
            await writer.drain()
        except Exception:
            self.ws_clients.discard(writer)

    async def broadcast_ws(self, text: str):
        if not self.ws_clients:
            return
        frame = build_ws_frame(text.encode("utf-8"), opcode=0x1)
        dead = []
        for client in list(self.ws_clients):
            if client.is_closing():
                dead.append(client)
                continue
            try:
                client.write(frame)
                await client.drain()
            except Exception:
                dead.append(client)
        for client in dead:
            self.ws_clients.discard(client)

    async def send_to_tcp(self, raw_line: str) -> bool:
        if not self.tcp_writer or self.tcp_writer.is_closing() or not self.tcp_connected:
            return False
        try:
            self.tcp_writer.write((raw_line.strip() + "\n").encode("utf-8"))
            await self.tcp_writer.drain()
            return True
        except Exception:
            self.tcp_connected = False
            return False

    async def tcp_connection_loop(self):
        while True:
            try:
                self.tcp_reader, self.tcp_writer = await asyncio.open_connection(TCP_HOST, TCP_PORT)
                self.tcp_connected = True
                print(f"[TCP-Клиент] Подключен к tcpserver.py ({TCP_HOST}:{TCP_PORT})")

                await self.broadcast_ws(json.dumps({
                    "event": "bridge_status",
                    "tcpConnected": True,
                }, ensure_ascii=False))

                await self.send_to_tcp(json.dumps({"type": "get_state"}))

                while True:
                    line = await self.tcp_reader.readline()
                    if not line:
                        print("[TCP-Клиент] tcpserver.py закрыл соединение")
                        break
                    text = line.decode("utf-8", errors="replace").strip()
                    if not text:
                        continue
                    try:
                        parsed = json.loads(text)
                        if parsed.get("event") == "kitchen_state":
                            self.last_kitchen_state = text
                    except json.JSONDecodeError:
                        pass
                    await self.broadcast_ws(text)

            except (ConnectionRefusedError, OSError):
                if self.tcp_connected:
                    print("[TCP-Клиент] Соединение с tcpserver.py потеряно")
            except Exception as exc:
                print(f"[TCP-Клиент] Ошибка: {exc}")

            self.tcp_connected = False
            if self.tcp_writer and not self.tcp_writer.is_closing():
                self.tcp_writer.close()
            self.tcp_reader = None
            self.tcp_writer = None

            await self.broadcast_ws(json.dumps({
                "event": "bridge_status",
                "tcpConnected": False,
            }, ensure_ascii=False))

            await asyncio.sleep(2.0)

    async def handle_ws_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        peer = writer.get_extra_info("peername")
        try:
            raw_headers = await reader.readuntil(b"\r\n\r\n")
        except Exception:
            writer.close()
            return

        header_text = raw_headers.decode("utf-8", errors="replace")
        ws_key = None
        for line in header_text.split("\r\n"):
            if line.lower().startswith("sec-websocket-key:"):
                ws_key = line.split(":", 1)[1].strip()
                break

        if not ws_key:
            writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\nWebSocket required")
            await writer.drain()
            writer.close()
            return

        accept = base64.b64encode(
            hashlib.sha1((ws_key + WS_GUID).encode("utf-8")).digest()
        ).decode("ascii")

        handshake = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        )
        writer.write(handshake.encode("ascii"))
        await writer.drain()

        self.ws_clients.add(writer)
        print(f"[WS-Мост] React подключился: {peer}")

        await self.send_ws_text(writer, json.dumps({
            "event": "bridge_status",
            "tcpConnected": self.tcp_connected,
        }, ensure_ascii=False))

        if self.tcp_connected:
            await self.send_to_tcp(json.dumps({"type": "get_state"}))
        elif self.last_kitchen_state:
            await self.send_ws_text(writer, self.last_kitchen_state)

        try:
            while True:
                payload, opcode = await read_ws_message(reader)
                if opcode == 0x8 or payload is None:
                    break
                if opcode == 0x9: 
                    writer.write(build_ws_frame(payload, opcode=0xA))
                    await writer.drain()
                    continue
                if opcode == 0x1:
                    text = payload.decode("utf-8", errors="replace").strip()
                    if not text:
                        continue
                    sent = await self.send_to_tcp(text)
                    if not sent:
                        await self.send_ws_text(writer, json.dumps({
                            "event": "error",
                            "message": "Нет подключения к TCP-серверу кухни (127.0.0.1:8888)",
                        }, ensure_ascii=False))
        except (asyncio.IncompleteReadError, ConnectionResetError, BrokenPipeError):
            pass
        finally:
            self.ws_clients.discard(writer)
            if not writer.is_closing():
                writer.close()
                try:
                    await writer.wait_closed()
                except Exception:
                    pass
            print(f"[WS-Мост] React отключился: {peer}")

async def cli_reader_task(reader: asyncio.StreamReader):
    while True:
        try:
            data = await reader.readline()
            if not data:
                print("\nСервер закрыл соединение")
                break
            print(f"\nОтвет: {data.decode('utf-8', errors='replace').strip()}")
        except Exception:
            break


async def cli_input_task(writer: asyncio.StreamWriter):
    while True:
        msg = await asyncio.to_thread(input, "Введите заказ: ")
        if msg.strip().lower() == "exit":
            break
        if not msg.strip():
            continue
        writer.write((msg.strip() + "\n").encode("utf-8"))
        await writer.drain()


async def run_cli():
    reader, writer = await asyncio.open_connection(TCP_HOST, TCP_PORT)
    t1 = asyncio.create_task(cli_reader_task(reader))
    t2 = asyncio.create_task(cli_input_task(writer))
    _, pending = await asyncio.wait([t1, t2], return_when=asyncio.FIRST_COMPLETED)
    for task in pending:
        task.cancel()
    writer.close()
    await writer.wait_closed()
    print("Клиент закрыт")


async def run_bridge():
    bridge = TcpWebSocketBridge()
    ws_server = await asyncio.start_server(bridge.handle_ws_client, WS_HOST, WS_PORT)
    print(f"[WS-Мост] WebSocket запущен на ws://{WS_HOST}:{WS_PORT} -> TCP {TCP_HOST}:{TCP_PORT}")

    async with ws_server:
        await asyncio.gather(
            ws_server.serve_forever(),
            bridge.tcp_connection_loop(),
        )


if __name__ == "__main__":
    if "--cli" in sys.argv:
        asyncio.run(run_cli())
    else:
        asyncio.run(run_bridge())
