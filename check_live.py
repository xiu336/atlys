"""Local smoke check; no external API calls or account data."""
import json
import urllib.request
import urllib.error
URL="http://127.0.0.1:8031"
try:
    print("Health:",json.loads(urllib.request.urlopen(URL+"/api/health",timeout=3).read()))
    state=json.loads(urllib.request.urlopen(URL+"/api/bootstrap",timeout=3).read())["state"]
    state["owned"][0]["status"]=[]
    req=urllib.request.Request(URL+"/api/analyze",data=json.dumps({"state":state,"mode":"demo"}).encode(),headers={"Content-Type":"application/json"},method="POST")
    try:
        response=urllib.request.urlopen(req,timeout=3)
        print("Malformed input status:",response.status)
    except urllib.error.HTTPError as error:
        print("Malformed input status:",error.code)
except (OSError,ValueError) as error:
    print("Local server unavailable:",type(error).__name__)
