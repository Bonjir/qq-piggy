"""One-shot reactions for the latest messages in explicitly configured QQ groups."""
import argparse
import napcat_client
from bootstrap import prepare_environment
import json
import math
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime

ROOT = Path(__file__).resolve().parent


def read_config(path):
    path = Path(path).resolve()
    if not path.exists():
        raise ValueError("请复制 config.example.json 为 config.json，填写账号和群号；内置 NapCat 路径无需修改")
    c = json.loads(path.read_text(encoding="utf-8-sig"))
    for key in ("account", "emoji_id"):
        c[key] = str(c[key])
        if not c[key].isdigit() or int(c[key]) <= 0:
            raise ValueError(f"{key} 必须是正整数编号")
    if not isinstance(c.get("groups"), list) or not c["groups"]:
        raise ValueError("groups 必须填写至少一个群号")
    c["groups"] = list(dict.fromkeys(str(g) for g in c["groups"]))
    if any(not g.isdigit() or int(g) <= 0 for g in c["groups"]):
        raise ValueError("groups 中只能填写群号")
    if type(c["recent_count"]) is not int or not 1 <= c["recent_count"] <= 100:
        raise ValueError("recent_count 范围为 1 到 100")
    for key, minimum in (("interval_seconds", 0.5), ("login_timeout_seconds", 30)):
        v = float(c[key])
        if not math.isfinite(v) or v < minimum:
            raise ValueError(f"{key} 必须不小于 {minimum}")
        c[key] = v
    for key in ("napcat_runtime", "napcat_node", "napcat_entry"):
        value = c.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{key} 必须填写路径")
        target = Path(value).expanduser()
        c[key] = str(target if target.is_absolute() else path.parent / target)
    return c


def select_recent(messages, group, count):
    unique = {}
    for m in messages:
        if str(m.get("group_id")) != str(group) or m.get("message_type") != "group":
            continue
        if m.get("message_id") is None or not m.get("message"):
            continue
        # No sender filtering: text, images and other member messages are included.
        unique[str(m["message_id"])] = m
    return sorted(unique.values(), key=lambda m: (int(m.get("time", 0)),
                  int(m.get("real_seq") or 0)), reverse=True)[:count]


class QRPage:
    def __init__(self, runtime, account):
        self.state = {"message": f"请用 QQ {account} 扫码并确认登录", "done": False}
        self.runtime = runtime
        nonce = secrets.token_urlsafe(24)
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                if path == f"/{nonce}/":
                    body = ('''<!doctype html><meta charset="utf-8"><title>QQ 一键贴猪头 · 登录</title>
<style>body{font:20px system-ui;text-align:center;padding:40px;background:#f5f7fb}img{width:294px;height:294px;image-rendering:pixelated;background:white;padding:20px;border-radius:12px}p{white-space:pre-wrap}</style>
<h1>QQ 一键贴猪头</h1><p id="s"></p><img id="q"><p>二维码会自动更新。扫码前请退出同账号的电脑版 QQ。<br>登录成功后脚本自动继续，可以关闭此页。</p>
<script>async function tick(){try{let s=await(await fetch('state',{cache:'no-store'})).json();document.getElementById('s').textContent=s.message;if(s.done){document.getElementById('q').style.display='none';return;}document.getElementById('q').src='qr?t='+Date.now();setTimeout(tick,2000);}catch(e){document.getElementById('s').textContent='登录窗口已结束，请查看脚本窗口。';}}tick();</script>''').encode("utf-8")
                    content_type = "text/html; charset=utf-8"
                elif path == f"/{nonce}/state":
                    body = json.dumps(owner.state, ensure_ascii=False).encode("utf-8")
                    content_type = "application/json"
                elif path == f"/{nonce}/qr":
                    try:
                        body = (owner.runtime / "cache/qrcode.png").read_bytes()
                    except OSError:
                        self.send_error(503)
                        return
                    content_type = "image/png"
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/{nonce}/"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def ensure_login(c, control=napcat_client):
    runtime = Path(c["napcat_runtime"])
    settings = prepare_environment(c)
    try:
        with socket.create_connection(("127.0.0.1", settings["port"]), timeout=1):
            pass
    except OSError:
        exe = Path(c["napcat_node"])
        entry = Path(c["napcat_entry"])
        if not exe.is_file() or not entry.is_file():
            raise RuntimeError(f"找不到 NapCat：{exe}")
        env = dict(os.environ, NAPCAT_WORKDIR=str(runtime),
                   NAPCAT_QQ_DATA_DIR=str(runtime / "qq-data"))
        with (runtime / "boot.stdout.log").open("ab") as out, (runtime / "boot.stderr.log").open("ab") as err:
            subprocess.Popen([str(exe), str(entry)], cwd=str(entry.parent), env=env,
                             stdout=out, stderr=err,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print("正在启动 NapCat……", flush=True)
    deadline = time.monotonic() + 60
    while True:
        try:
            ui = control.WebUI(runtime)
            break
        except Exception:
            if time.monotonic() >= deadline:
                raise RuntimeError("NapCat WebUI 未就绪，请检查运行目录或端口占用")
            time.sleep(2)
    status = ui.call("QQLogin/CheckLoginStatus")
    if not status.get("isLogin"):
        print(f"尝试快捷登录 {c['account']}……", flush=True)
        try:
            ui.call("QQLogin/SetQuickLogin", uin=c["account"])
        except Exception:
            print("快捷登录未完成，将显示二维码。", flush=True)
    status = ui.call("QQLogin/CheckLoginStatus")
    page = None
    try:
        if not status.get("isLogin"):
            if not status.get("qrLoginAccepted"):
                ui.call("QQLogin/RefreshQRcode")
            page = QRPage(runtime, c["account"])
            webbrowser.open(page.url)
            print("请在打开的浏览器中扫码。若没有自动打开，请访问：\n" + page.url, flush=True)
            deadline = time.monotonic() + c["login_timeout_seconds"]
            last_refresh = time.monotonic()
            while not status.get("isLogin"):
                if time.monotonic() >= deadline:
                    raise RuntimeError("等待扫码超时，重新双击即可再试")
                time.sleep(2)
                status = ui.call("QQLogin/CheckLoginStatus")
                err = status.get("loginError", "")
                page.state["message"] = f"请用 QQ {c['account']} 扫码并确认登录" + ("\n" + err if err else "")
                if time.monotonic() - last_refresh > 90 and status.get("loginPhase") == "waiting_qrcode":
                    ui.call("QQLogin/RefreshQRcode")
                    last_refresh = time.monotonic()
        info = ui.call("QQLogin/GetQQLoginInfo")
        if str(info.get("uin")) != c["account"]:
            raise RuntimeError(f"当前登录 {info.get('uin')}，配置要求 {c['account']}，已停止操作。请先在 NapCat 切换账号。")
        if page:
            page.state.update(message=f"{c['account']} 登录成功，正在处理群消息。", done=True)
            time.sleep(2.2)
        return ui
    finally:
        if page:
            page.close()


def ensure_api(ui, c, client_module=napcat_client):
    cfg = ui.call("OB11Config/GetConfig")
    servers = cfg.setdefault("network", {}).setdefault("httpServers", [])
    server = next((s for s in servers if s.get("enable") and s.get("host") in ("127.0.0.1", "localhost")), None)
    if server is None:
        # Select an unused local port; never expose the service to the LAN.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = {"name": "one-click-pig", "enable": True, "host": "127.0.0.1", "port": port,
                  "enableCors": False, "enableWebsocket": False, "messagePostFormat": "array",
                  "token": secrets.token_hex(24), "debug": False}
        servers.append(server)
        ui.call("OB11Config/SetConfig", config=json.dumps(cfg))
    # Keep the selected endpoint and token in memory only.
    client = client_module.NapCat(server)
    for attempt in range(10):
        try:
            if str(client.call("get_login_info")["user_id"]) != c["account"]:
                raise RuntimeError("API 登录账号与配置不一致")
            return client
        except OSError:
            if attempt == 9:
                raise
            time.sleep(1)


def execute(client, c, dry_run=False):
    report = []
    for group in c["groups"]:
        try:
            messages = client.call("get_group_msg_history", group_id=group,
                                   count=max(20, c["recent_count"]), reverseOrder=False)["messages"]
            selected = select_recent(messages, group, c["recent_count"])
            print(f"群 {group}：选中最近 {len(selected)} 条消息", flush=True)
            for m in selected:
                row = {"group_id": group, "message_id": m["message_id"], "user_id": m.get("user_id")}
                try:
                    if dry_run:
                        row["status"] = "preview"
                    else:
                        # Recheck identity and group before each write; never substitute another message.
                        live = client.call("get_msg", message_id=str(m["message_id"]))
                        if str(live.get("group_id")) != group:
                            raise RuntimeError("消息所属群不匹配")
                        kind = "2" if len(c["emoji_id"]) > 3 else "1"
                        params = dict(message_id=str(m["message_id"]), emojiId=c["emoji_id"], emojiType=kind, count=100)
                        before = client.call("fetch_emoji_like", **params)
                        if any(str(u.get("tinyId")) == c["account"] for u in before["emojiLikesList"]):
                            row["status"] = "already_present"
                        else:
                            client.call("set_msg_emoji_like", message_id=str(m["message_id"]), emoji_id=c["emoji_id"], set=True)
                            time.sleep(c["interval_seconds"])
                            after = client.call("fetch_emoji_like", **params)
                            row["status"] = "record_verified" if any(str(u.get("tinyId")) == c["account"] for u in after["emojiLikesList"]) else "unverified"
                    print(f"  消息 {m['message_id']}：{row['status']}", flush=True)
                except Exception as exc:
                    row.update(status="failed", error=str(exc))
                    print(f"  失败：{exc}", flush=True)
                report.append(row)
        except Exception as exc:
            report.append({"group_id": group, "status": "failed", "error": str(exc)})
            print(f"群 {group} 处理失败：{exc}", flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(ROOT / "config.json"))
    parser.add_argument("--dry-run", action="store_true", help="只预览目标消息，不贴表情")
    args = parser.parse_args()
    c = read_config(args.config)
    (ROOT / "logs").mkdir(exist_ok=True)
    # Prevent two double-clicks from interleaving operations.
    lock = (ROOT / "logs/run.lock").open("a+b")
    lock.seek(0, 2)
    if lock.tell() == 0:
        lock.write(b"0")
        lock.flush()
    lock.seek(0)
    import msvcrt
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        lock.close()
        raise RuntimeError("脚本已经在运行，请查看已打开的窗口")
    try:
        ui = ensure_login(c)
        client = ensure_api(ui, c)
        report = execute(client, c, args.dry_run)
        output = ROOT / "logs" / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
        output.write_text(json.dumps({"account": c["account"], "emoji_id": c["emoji_id"],
                          "dry_run": args.dry_run, "verification_scope": "server_record_only", "results": report},
                          ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"完成。结果保存在：{output}\n提示：回应记录成功不保证手机 QQ 能显示图案。")
        return 1 if any(r["status"] in ("failed", "unverified") for r in report) else 0
    finally:
        lock.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("已停止。已经贴出的表情会保留。")
        sys.exit(130)
    except Exception as exc:
        print(f"运行失败：{exc}", file=sys.stderr)
        sys.exit(1)
