"""Local-only NapCat WebUI and OneBot HTTP clients (Python standard library)."""
import hashlib
import json
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler


class WebUI:
    def __init__(self, runtime):
        config = json.loads((Path(runtime) / "config/webui.json").read_text(encoding="utf-8-sig"))
        self.base = f"http://127.0.0.1:{config['port']}/api"
        self.http = build_opener(ProxyHandler({}))
        self.credential = ""
        password_hash = hashlib.sha256((config["token"] + ".napcat").encode()).hexdigest()
        self.credential = self.call("auth/login", hash=password_hash)["Credential"]

    def call(self, path, **params):
        req = Request(self.base + "/" + path, data=json.dumps(params).encode(),
                      headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.credential})
        with self.http.open(req, timeout=25) as response:
            result = json.load(response)
        if result.get("code") != 0:
            raise RuntimeError(f"{path}: WebUI 请求失败（code={result.get('code')}）")
        return result.get("data")


class NapCat:
    def __init__(self, server):
        host = server.get("host", "127.0.0.1")
        if host in ("0.0.0.0", "::", ""):
            host = "127.0.0.1"
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("此工具只连接本机服务")
        self.url = f"http://{'[' + host + ']' if ':' in host else host}:{server['port']}"
        self.token = server.get("token", "")
        self.http = build_opener(ProxyHandler({}))

    def call(self, action, **params):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        req = Request(self.url + "/" + action,
                      data=json.dumps(params, ensure_ascii=False).encode("utf-8"),
                      headers=headers, method="POST")
        with self.http.open(req, timeout=30) as response:
            result = json.load(response)
        if result.get("status") != "ok" or result.get("retcode") != 0:
            raise RuntimeError(f"{action}: 请求失败（retcode={result.get('retcode')}）")
        data = result.get("data")
        if isinstance(data, dict) and "result" in data:
            code = data["result"]
            if code is False or (type(code) is int and code != 0):
                raise RuntimeError(f"{action} 内核失败: code={code}")
        return data
