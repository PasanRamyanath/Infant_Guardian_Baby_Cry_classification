import json
import urllib.request
import urllib.error


def http_post_json(url: str, obj: object, timeout: float = 10.0):
    data = json.dumps(obj).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8")


def http_get(url: str, timeout: float = 10.0):
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8")


def main():
    base = "https://babycry-classifier.azurewebsites.net/api"
    key = "consume_test"

    st, body = http_post_json(f"{base}/publish", {"key": key, "payload": {"hello": "world"}})
    print("publish", st, body)

    st, body = http_get(f"{base}/inbox?key={key}")
    print("inbox", st, body)

    st, body = http_get(f"{base}/consume?key={key}")
    print("consume1", st, body)

    st, body = http_get(f"{base}/consume?key={key}")
    print("consume2", st, body)


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as e:
        print("HTTPError", e.code, e.read().decode("utf-8"))
        raise
