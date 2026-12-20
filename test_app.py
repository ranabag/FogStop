import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch, MagicMock

import app


def call(path="/trip", data=None, params=None, marked=True):
    method = "POST" if data is not None else "GET"
    event = {"version": "2.0", "rawPath": path, "rawQueryString": "",
             "requestContext": {"stage": "$default", "requestId": "unit-test",
                                "http": {"path": path, "method": method}},
             "body": json.dumps(data) if data is not None else None,
             "headers": {"x-fogstop": "demo"} if marked else {},
             "queryStringParameters": params or {}}
    res = app.handler(event, None)
    return res["statusCode"], json.loads(res["body"])


def publish(delay=30, version=0, reason="fog", marked=True):
    return call("/dispatch", dict(reason=reason, version=version, delay=delay), marked=marked)[0]


class TripTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        storage = patch.multiple(app, TABLE=None, DB=str(Path(tmp.name, "test.db")))
        storage.start()
        self.addCleanup(storage.stop)

    def test_initial_window(self):
        status, d = call()
        self.assertEqual((status, d["stops"][3]["eta"], d["stops"][3]["earliest"],
                          d["leave"], d["remaining"], d["extra"]), (200,478,474,465,10,10))
        self.assertIn("Powertools", d["engine"])

    def test_update_and_history(self):
        self.assertEqual(publish(), 200)
        d = call()[1]
        self.assertEqual((d["leave"], d["remaining"],d["stops"][1]["eta"]), (477,22,452))
        self.assertEqual(len(d["history"]), 2)

    def test_two_simultaneous_writers(self):
        call()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(publish, [24, 27])), [200,409])
        self.assertEqual(call()[1]["version"], 1)

    def test_cancel_and_restore(self):
        self.assertEqual(publish(0, 0, "cancel"), 200)
        d = call()[1]
        self.assertEqual((d["status"], d["leave"], d["stops"][3]["eta"]), ("cancel",None,None))
        self.assertEqual(call(params={"stop":"1"})[1]["status"], "past")
        self.assertEqual(publish(18, 1), 200)
        self.assertEqual(call()[1]["status"], "wait")

    def test_reset_cannot_replay_old_write(self):
        self.assertEqual(publish(), 200)
        self.assertEqual(call("/dispatch", {"reset":True,"version":1})[0],200)
        self.assertEqual(publish(), 409)
        self.assertEqual(call()[1]["delay"], 18)

    def test_edge_statuses(self):
        for q, status in [({"walk":"30"},"short"),({"stop":"2"},"go"),({"stop":"0"},"past")]:
            self.assertEqual(call(params=q)[1]["status"],status)

    def test_invalid_writes(self):
        self.assertEqual(publish(marked=False), 403)
        for delay in (-1, 9, 61, True, 12.5, "20"):
            self.assertEqual(publish(delay),400)
        self.assertEqual(publish(0,0,"replacement"),400)
        self.assertEqual(call()[1]["version"],0)

    def test_invalid_preferences(self):
        for q in ({"walk":"31"},{"early":"-1"},{"stop":"5"},{"walk":"abc"}):
            self.assertEqual(call(params=q)[0],400)

    def test_invalid_body_does_not_update(self):
        for payload in ([], "bad", {"version":True,"reset":True}, {"delay":18},
                        {"version":0,"delay":10,"reason":"cancel"}):
            self.assertEqual(call("/dispatch", payload)[0],400)
        self.assertEqual(call()[1]["version"],0)

    def test_traffic_and_history_limit(self):
        for i in range(12):
            self.assertEqual(publish(10+i,i,"traffic"),200)
        d=call()[1]
        self.assertEqual([h["version"] for h in d["history"]],list(range(12,4,-1)))
        self.assertEqual(d["reason"],"traffic")
        self.assertEqual(d["stops"][0]["eta"],443)

    def test_departure_equality(self):
        # At 07:35 a 19-minute walk reaches the earliest arrival exactly.
        self.assertEqual(call(params={"walk":"19","early":"0"})[1]["status"],"go")
        self.assertEqual(call(params={"walk":"20","early":"0"})[1]["status"],"short")
        self.assertEqual(call(params={"walk":"18","early":"0"})[1]["remaining"],1)

    def test_dynamo_adapter_with_stub(self):
        class Conflict(Exception):
            pass
        table=MagicMock()
        table.meta.client.exceptions.ConditionalCheckFailedException=Conflict
        table.get_item.return_value={}
        with patch.object(app, "TABLE", "test"),patch.object(app,"table",table,create=True):
            self.assertEqual(publish(30),200)
            args=table.put_item.call_args.kwargs
            self.assertEqual(args["ExpressionAttributeValues"],{":expected":0})
            self.assertEqual(args["Item"]["version"],1)
            table.get_item.return_value={"Item":args["Item"]}
            self.assertEqual(call()[1]["leave"],477)
            table.put_item.side_effect=Conflict()
            self.assertEqual(publish(45,1),409)
            self.assertEqual(call()[1]["delay"],30)

    def test_all_forecast_combinations(self):
        for delay in range(10,61):
            state = dict(app.initial(), delay=delay)
            for stop in range(2,5):
                for walk in range(1,31):
                    for early in range(16):
                        d = app.project(state,stop,walk,early,"test")
                        s = d["stops"][stop]
                        self.assertLessEqual(s["earliest"],s["eta"])
                        self.assertEqual(d["leave"] + walk + early,s["earliest"])
                        self.assertTrue(0 <= d["extra"] <= d["remaining"])
                        self.assertEqual(d["status"] == "wait", d["leave"] > state["now"])


if __name__ == "__main__":
    unittest.main()
