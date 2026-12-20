"""FogStop. One simulated trip, a shared versioned feed and private rider preferences."""
import json
import os
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock

from aws_lambda_powertools import Logger, __version__
from aws_lambda_powertools.event_handler import APIGatewayHttpResolver, Response

ROOT = Path(__file__).resolve().parent
DB = os.getenv("FOGSTOP_DB", "/tmp/fogstop.sqlite" if os.getenv("VERCEL") else str(ROOT / "trip.sqlite"))
api = APIGatewayHttpResolver()
log = Logger(service="fogstop")
# Minutes past midnight on a fictional winter weekday in Delhi.
STOPS = [
    ("Rajouri Garden", "राजौरी गार्डन", 425),
    ("Punjabi Bagh", "पंजाबी बाग", 434),
    ("Ashok Vihar", "अशोक विहार", 447),
    ("Model Town", "मॉडल टाउन", 460),
    ("Vishwavidyalaya", "विश्वविद्यालय", 472),
]
REASONS = ("fog", "traffic", "cancel")
TABLE = os.getenv("TRIP_TABLE")
if TABLE:
    import boto3
    table = boto3.resource("dynamodb").Table(TABLE)

def initial():
    return dict(version=0, now=455, delay=18, reason="fog", history=[
        dict(now=455, delay=18, reason="fog", version=0)])

def database():
    conn = sqlite3.connect(DB, timeout=4)
    conn.execute("CREATE TABLE IF NOT EXISTS trip (id INTEGER PRIMARY KEY, version INTEGER, data TEXT)")
    conn.execute("INSERT OR IGNORE INTO trip VALUES (1,0,?)", (json.dumps(initial()),))
    conn.commit()
    return conn

def read():
    if TABLE:
        item = table.get_item(Key={"id": "08"}, ConsistentRead=True).get("Item")
        return json.loads(item["data"]) if item else initial()
    with closing(database()) as db:
        return json.loads(db.execute("SELECT data FROM trip WHERE id=1").fetchone()[0])

def commit(state):
    previous = state["version"] - 1
    data = json.dumps(state)
    if TABLE:
        try:
            table.put_item(Item={"id": "08", "version": previous + 1, "data": data},
                           ConditionExpression="attribute_not_exists(id) OR #v = :expected",
                           ExpressionAttributeNames={"#v": "version"},
                           ExpressionAttributeValues={":expected": previous})
            return True
        except table.meta.client.exceptions.ConditionalCheckFailedException:
            return False
    with closing(database()) as db, db:
        return db.execute("UPDATE trip SET version=?, data=? WHERE id=1 AND version=?",
                          (previous + 1, data, previous)).rowcount == 1

def project(state, stop, walk, early, request_id, elapsed=0):
    now, delay = state["now"] + elapsed, state["delay"]
    cancelled = state["reason"] == "cancel"
    rows = []
    for i, (en, hi, scheduled) in enumerate(STOPS):
        # Actual departures are immutable. Later forecasts are scenario estimates.
        passed = i < 2
        eta = scheduled + 18 if passed else None if cancelled else scheduled + delay
        # Model two minutes of possible recovery per remaining leg, at most.
        margin = 0 if passed or cancelled else min(2 * (i - 1), delay, eta - state["now"])
        passed = passed or (eta is not None and eta < now)
        rows.append(dict(en=en, hi=hi, scheduled=scheduled, eta=eta, passed=passed,
                         margin=margin, earliest=None if eta is None else eta - margin))
    target = rows[stop]
    eta = target["eta"]
    leave = None if cancelled or target["passed"] else target["earliest"] - walk - early
    # Only count extra indoor time still available at the current demo minute.
    remaining = max(0, leave - now) if leave is not None else 0
    status = ("past" if target["passed"] else "cancel" if cancelled else
              "short" if now + walk > target["earliest"] else "go" if not remaining else "wait")
    return {**state, "now": now, "stops": rows, "stop": stop, "walk": walk, "early": early,
            "leave": leave, "remaining": remaining, "extra": min(remaining, delay - target["margin"]),
            "status": status, "engine": "AWS Lambda Powertools " + __version__,
            "store": "Amazon DynamoDB" if TABLE else "Temporary SQLite" if os.getenv("VERCEL") else "Local SQLite",
            "request": request_id}

def result(data, code=200):
    return Response(status_code=code, content_type="application/json", body=json.dumps(data),
                    headers={"Cache-Control": "no-store"})

@api.get("/")
def index():
    return Response(status_code=200, content_type="text/html; charset=utf-8",
                    body=(ROOT/"index.html").read_text(encoding="utf-8"),
                    headers={"Cache-Control": "no-store"})

@api.get("/trip")
def trip():
    q = api.current_event.query_string_parameters or {}
    try:
        stop, walk, early = [int(q.get(key, default)) for key, default in
                              (("stop", 3), ("walk", 6), ("early", 3))]
        elapsed = int(q.get("elapsed", 0))
        if not (0 <= stop < len(STOPS) and 1 <= walk <= 30 and 0 <= early <= 15 and 0 <= elapsed <= 1440):
            raise ValueError()
    except (ValueError, TypeError):
        return result({"error": "Invalid pickup, walk or buffer."}, 400)
    return result(project(read(), stop, walk, early, api.current_event.request_context.request_id, elapsed))

@api.post("/dispatch")
def dispatch():
    event = api.current_event
    if event.headers.get("x-fogstop") != "demo":
        return result({"error": "Requires the demo dispatch client."}, 403)
    try:
        data = event.json_body
    except (ValueError, TypeError):
        data = None
    if not isinstance(data, dict) or type(data.get("version")) is not int:
        return result({"error": "Expected a versioned update."}, 400)
    state = read()
    if state["version"] != data["version"]:
        return result({"error": "Trip changed. Refresh before publishing."}, 409)
    version = state["version"] + 1
    if data.get("reset") is True:
        state = initial()
        state["history"][0]["version"] = version
    else:
        delay, reason = data.get("delay"), data.get("reason")
        if (type(delay) is not int or reason not in REASONS or
                (delay != 0 if reason == "cancel" else not 10 <= delay <= 60)):
            return result({"error": "Invalid delay or reason."}, 400)
        state.update(delay=delay, reason=reason)
        state["history"] = [dict(now=state["now"], delay=delay, reason=reason,
                                 version=version)] + state["history"][:7]
    state["version"] = version
    if not commit(state):
        return result({"error": "Conflicting update."}, 409)
    log.info("Trip updated", extra={"trip": "08", "version": version, "delay": state["delay"],
                                    "reason": state["reason"], "request": event.request_context.request_id})
    return result({"version": version})

resolver_lock = Lock()

def handler(event, context):
    # Powertools keeps current_event on the resolver. Isolate concurrent local requests.
    with resolver_lock:
        return api.resolve(event, context)

class Local(BaseHTTPRequestHandler):
    """Forward loopback requests to the same AWS HTTP API v2 handler as Lambda."""
    def do_GET(self):
        if self.headers.get("Host") not in (f"127.0.0.1:{self.server.server_port}",
                                            f"localhost:{self.server.server_port}"):
            return self.send_error(403)
        url = urlsplit(self.path)
        if url.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 <= size <= 4096:
                return self.send_error(413)
            body = self.rfile.read(size).decode() if size else None
        except ValueError:
            return self.send_error(400)
        event = {"version": "2.0", "rawPath": url.path, "rawQueryString": url.query,
                 "routeKey": "$default", "body": body, "isBase64Encoded": False,
                 "headers": {k.lower(): v for k, v in self.headers.items()},
                 "queryStringParameters": {k: v[-1] for k,v in parse_qs(url.query,keep_blank_values=True).items()},
                 "requestContext": {"stage": "$default", "requestId": str(uuid.uuid4()),
                    "timeEpoch": int(time.time()*1000), "http": {"method": self.command,
                    "path": url.path, "sourceIp": "127.0.0.1", "protocol": "HTTP/1.1"}}}
        response = handler(event, None)
        payload = response["body"].encode("utf-8")
        self.send_response(response["statusCode"])
        for k, v in response["headers"].items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_POST = do_GET

    def log_message(self, *args):
        pass


# Vercel Python WSGI entry point. Leave the Lambda and local handlers intact.
def app(environ, start_response):
    from http import HTTPStatus

    def reply(status, body, headers):
        payload = body.encode("utf-8")
        start_response(f"{status} {HTTPStatus(status).phrase}",
                       list(headers.items()) + [("Content-Length", str(len(payload)))])
        return [payload]

    path = environ["PATH_INFO"]
    method = environ["REQUEST_METHOD"]
    query = environ.get("QUERY_STRING", "")
    try:
        size = int(environ.get("CONTENT_LENGTH") or 0)
        if not 0 <= size <= 4096:
            return reply(413, "Body too large", {"Content-Type": "text/plain"})
        body = environ["wsgi.input"].read(size).decode("utf-8") if size else None
    except ValueError:
        return reply(400, "Bad request", {"Content-Type": "text/plain"})
    event = {
        "version": "2.0", "rawPath": path, "rawQueryString": query,
        "routeKey": "$default", "body": body, "isBase64Encoded": False,
        "headers": {"x-fogstop": environ.get("HTTP_X_FOGSTOP", ""),
                    "content-type": environ.get("CONTENT_TYPE", "")},
        "queryStringParameters": {k: v[-1] for k, v in parse_qs(query, keep_blank_values=True).items()},
        "requestContext": {"stage": "$default", "requestId": str(uuid.uuid4()),
            "timeEpoch": int(time.time()*1000), "http": {"method": method,
            "path": path, "sourceIp": environ.get("REMOTE_ADDR", "127.0.0.1"),
            "protocol": environ.get("SERVER_PROTOCOL", "HTTP/1.1")}}
    }
    response = handler(event, None)
    return reply(response["statusCode"], response["body"], response["headers"])

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8734"))
    print(f"FogStop at http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Local).serve_forever()

