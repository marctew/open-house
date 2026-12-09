def header_of(o): return (o or {}).get("header") or {}
def error_response(req, t, m): return {"header": {"name": "ErrorResponse"}, "payload": {"type": t, "message": m}}
def handle(req, state): return {"stub": True}
