"""Local-only Buyright prototype. Start with python app.py or run.bat."""
from __future__ import annotations

import os
import json
import queue
import threading
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, Response, jsonify, request, send_from_directory
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge

from agent_runtime import ModelError, model_config, run_agent, test_connection

ROOT = Path(__file__).resolve().parent


def create_app():
    app = Flask(__name__, static_folder=str(ROOT / "static"), static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = 512 * 1024
    app.json.ensure_ascii = False

    @app.before_request
    def local_requests():
        request.max_content_length = (3 * 1024 * 1024 if request.path == "/api/orders/extract" else 512 * 1024)
        if request.method == "POST":
            origin = request.headers.get("Origin")
            if origin and urlsplit(origin).netloc != request.host:
                return jsonify(error="请从本机 Demo 页面发起操作。"), 403
        return None

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def json_body():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise ValueError("请提交有效的 JSON 对象。")
        return body

    @app.get("/")
    def index():
        return send_from_directory(ROOT / "static", "index.html")

    @app.get("/pricing.html")
    def pricing():
        return send_from_directory(ROOT / "static", "pricing.html")

    @app.get("/api/health")
    def health():
        return jsonify(ok=True, name="buyright", version="0.4.0")

    @app.get("/api/bootstrap")
    def bootstrap():
        import engine
        return jsonify(engine.bootstrap())

    def analysis_input():
        import engine
        body = json_body()
        mode = body.get("mode", "demo")
        if mode not in ("demo", "model"):
            raise ValueError("请选择演示决策或模型 Agent 模式。")
        state = body.get("state")
        if not isinstance(state, dict):
            raise ValueError("请提供购物记录和本次需求。")
        state = engine.normalize_state(state)
        config = reviewer = None
        if mode == "model":
            config = model_config(body.get("model"))
            if "reviewer_model" in body and body["reviewer_model"] is not None:
                reviewer = model_config(body["reviewer_model"])
        return state, mode, config, reviewer

    @app.post("/api/analyze")
    def analyze():
        import engine
        state, mode, config, reviewer = analysis_input()
        if mode == "model":
            result = run_agent(state, config, reviewer_config=reviewer)
        else:
            result = engine.analyze(state)
            result["mode"] = "demo"
        return jsonify(result)

    @app.post("/api/analyze/stream")
    def analyze_stream():
        import engine
        state, mode, config, reviewer = analysis_input()
        events = queue.Queue(maxsize=128)
        cancelled = threading.Event()

        def emit(event):
            if cancelled.is_set():
                raise ModelError("页面已停止等待，本次流程结束。")
            events.put(event, timeout=1)

        def work():
            try:
                if mode == "model":
                    result = run_agent(state, config, reviewer_config=reviewer,
                                       event_callback=lambda event: emit({**event, "type": "progress"}))
                else:
                    emit({"type": "progress", "stage": "rules", "label": "规则演示",
                          "summary": "执行本地检查；本模式没有大模型回答或质检 Agent。", "attempt": 1})
                    result = engine.analyze(state)
                    result["mode"] = "demo"
                emit({"type": "result", "report": result})
            except (ValueError, ModelError) as error:
                if not cancelled.is_set():
                    emit({"type": "error", "error": str(error)})
            except Exception:
                if not cancelled.is_set():
                    emit({"type": "error", "error": "Agent 流程未能完成，请检查连接后重试。"})

        threading.Thread(target=work, daemon=True, name="buyright-agents").start()

        def stream():
            try:
                while True:
                    try:
                        event = events.get(timeout=15)
                    except queue.Empty:
                        yield json.dumps({"type": "heartbeat"}) + "\n"
                        continue
                    yield json.dumps(event, ensure_ascii=False) + "\n"
                    if event["type"] in ("result", "error"):
                        break
            finally:
                cancelled.set()

        return Response(stream(), content_type="application/x-ndjson; charset=utf-8",
                        headers={"X-Accel-Buffering": "no"})

    @app.post("/api/model/test")
    def model_test():
        return jsonify(test_connection(json_body()))

    @app.post("/api/orders/extract")
    def orders_extract():
        from order_import import extract_orders
        return jsonify(extract_orders(json_body()))

    @app.post("/api/records/validate")
    def records_validate():
        import engine
        return jsonify(state=engine.normalize_state(json_body().get("state")))

    @app.errorhandler(ValueError)
    @app.errorhandler(BadRequest)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(ModelError)
    def upstream(error):
        return jsonify(error=str(error)), 502

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(error):
        return jsonify(error="截图请求超过 3 MB，请裁切或压缩后重试。" if request.path=="/api/orders/extract" else "导入记录超过 512 KB，请减少商品和记录数量。"), 413

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("BUYRIGHT_PORT", "8031"))
    print(f"买对 Demo：http://127.0.0.1:{port}/", flush=True)
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
