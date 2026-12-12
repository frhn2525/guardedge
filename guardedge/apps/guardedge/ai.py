"""AI pod (laptop, cadangan Raspi): verifikasi ada orang di foto INTRUSI dengan YOLOv8n (ONNX Runtime)."""
import base64
import json
import os
import time

import cv2
import numpy as np
import onnxruntime as ort

from .common import NODE, VERSION, env_float, env_int, mqtt_client, setup_logging, topic, touch_health

log = setup_logging("ai")

MODEL = os.getenv("MODEL_PATH", "/app/model/yolov8n.onnx")
CONF = env_float("PERSON_CONF", 0.45)
SIZE = 640

opts = ort.SessionOptions()
opts.intra_op_num_threads = env_int("AI_THREADS", 4)
session = ort.InferenceSession(MODEL, sess_options=opts, providers=["CPUExecutionProvider"])
input_name = session.get_inputs()[0].name


def letterbox(img):
    h, w = img.shape[:2]
    r = SIZE / max(h, w)
    nh, nw = int(round(h * r)), int(round(w * r))
    canvas = np.full((SIZE, SIZE, 3), 114, dtype=np.uint8)
    top, left = (SIZE - nh) // 2, (SIZE - nw) // 2
    canvas[top:top + nh, left:left + nw] = cv2.resize(img, (nw, nh))
    return canvas, r, left, top


def detect_people(img):
    canvas, r, dx, dy = letterbox(img)
    blob = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None].astype(np.float32) / 255.0
    out = session.run(None, {input_name: blob})[0][0].T  # (8400, 84): cx, cy, w, h, 80 skor kelas
    scores = out[:, 4]  # kelas 0 COCO = person
    keep = scores > CONF
    boxes, scores = out[keep, :4], scores[keep]
    xywh = [[(cx - w / 2 - dx) / r, (cy - h / 2 - dy) / r, w / r, h / r] for cx, cy, w, h in boxes]
    idx = cv2.dnn.NMSBoxes(xywh, scores.tolist(), CONF, 0.45)
    return [(xywh[i], float(scores[i])) for i in np.array(idx).flatten()]


def on_message(client, userdata, msg):
    snap = json.loads(msg.payload)
    img = cv2.imdecode(np.frombuffer(base64.b64decode(snap["jpeg_b64"]), np.uint8), cv2.IMREAD_COLOR)
    t0 = time.perf_counter()
    people = detect_people(img)
    latency = (time.perf_counter() - t0) * 1000
    for (x, y, w, h), s in people:
        cv2.rectangle(img, (int(x), int(y)), (int(x + w), int(y + h)), (0, 255, 0), 2)
        cv2.putText(img, f"person {s:.2f}", (int(x), max(15, int(y) - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
    ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    result = {
        "event_id": snap.get("event_id"), "person": bool(people), "count": len(people),
        "confidence": max((s for _, s in people), default=0.0), "latency_ms": round(latency, 1),
        "node": NODE, "version": VERSION, "ts": int(time.time() * 1000),
        "annotated_b64": base64.b64encode(jpg.tobytes()).decode() if ok else None,
    }
    client.publish(topic("verify"), json.dumps(result), qos=1)
    log.info("Event %s: %d orang (conf %.2f) dalam %.0f ms", result["event_id"], result["count"], result["confidence"], latency)
    touch_health()


def main():
    t0 = time.perf_counter()
    session.run(None, {input_name: np.zeros((1, 3, SIZE, SIZE), np.float32)})
    log.info("Model %s siap di %s (warm-up %.0f ms)", MODEL, NODE, (time.perf_counter() - t0) * 1000)
    mqtt_client("ai", [(topic("snapshot"), 1)], on_message, log)
    while True:
        touch_health()
        time.sleep(5)


if __name__ == "__main__":
    main()
