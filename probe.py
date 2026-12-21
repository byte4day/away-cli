"""A fixed, read-only command for testing Away without an AI account."""
import json
import subprocess
import sys

def send(**event):
    print(json.dumps(event), flush=True)

for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("method") == "initialize":
        send(id=msg["id"], result={})
    elif msg.get("method") == "thread/start":
        send(id=msg["id"], result={"thread": {"id": "probe"}})
    elif msg.get("method") == "turn/start":
        send(id=msg["id"], result={})
        send(id="check", method="item/commandExecution/requestApproval",
             params={"command":"pwd","reason":"Read the current directory for the Away connection test"})
    elif msg.get("id") == "check":
        item = {"type":"commandExecution","id":"pwd","command":"pwd"}
        if msg["result"]["decision"] == "accept":
            send(method="item/started", params={"item":item})
            output = subprocess.check_output(["/bin/pwd"], text=True).strip()
            send(method="item/completed", params={"item":{**item,"exitCode":0,"status":"completed"}})
            answer = "Ran pwd successfully in " + output
        else:
            answer = "Denied. Command skipped."
        send(method="item/completed", params={"item":{"type":"agentMessage","text":answer}})
        send(method="turn/completed", params={"turn":{"status":"completed"}})
