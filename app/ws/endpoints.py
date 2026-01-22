from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.services.module_manager import module_manager
from app.services.ui_hub import ui_hub
from app.models.module import DeviceType
import json

ws_router = APIRouter()

@ws_router.websocket("/ws/device")
async def device_ws(ws: WebSocket):
    await ws.accept()
    module_id = None

    try:
        raw = await ws.receive_text()
        hello = json.loads(raw)
        if hello.get("type") != "hello":
            await ws.close()
            return

        module_id = hello.get("id")
        name = hello.get("name") or module_id
        ip = ws.client.host

        await module_manager.upsert_module(module_id, name, ip, ws)
        await module_manager.push_full_config_to_device(module_id)

        while True:
            msg = await ws.receive()
            if "text" in msg and msg["text"] is not None:
                payload = json.loads(msg["text"])
                if payload["type"] == "update_led":
                    led_data = payload["data"]
                    await module_manager.update_led_strip(module_id, led_data)
                elif payload["type"] == "update_servo":
                    servo_data = payload["data"]
                    await module_manager.update_servo(module_id, servo_data)
            elif "bytes" in msg and msg["bytes"] is not None:
                await module_manager.push_full_config_to_device(module_id)

    except WebSocketDisconnect:
        if module_id:
            await module_manager.set_offline(module_id)
    except Exception as e:
        print("device_ws error:", e)
        if module_id:
            await module_manager.set_offline(module_id)

@ws_router.websocket("/ws/client")
async def client_ws(ws: WebSocket):
    await ws.accept()

    try:
        while True:
            msg = await ws.receive_text()
            command = json.loads(msg)

            module_id = command.get("module_id")
            if not module_id:
                continue

            module_ws = await module_manager.get_module_ws(module_id)
            if module_ws:
                await module_ws.send_text(json.dumps(command.get("data")))
            else:
                print(f"Module {module_id} not connected")
    except WebSocketDisconnect:
        print("Client disconnected")

@ws_router.websocket("/ws/ui")
async def ui_ws(ws: WebSocket):
    await ui_hub.connect(ws)

    modules = [m.dict() for m in await module_manager.list_modules()]
    print("modules sent to client: ", modules)
    await ws.send_text(json.dumps({"type": "init", "modules": modules}))

    try:
        while True:
            _ = await ws.receive_text()
    except WebSocketDisconnect:
        await ui_hub.disconnect(ws)
    except Exception:
        await ui_hub.disconnect(ws)
