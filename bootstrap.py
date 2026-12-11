"""Install the bundled, unmodified NapCat distribution without downloading files."""
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import secrets
import socket
import stat
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
BUNDLE = ROOT / "vendor/napcat"
REQUIRED = ("node.exe", "index.js", "wrapper.node", "napcat/napcat.mjs")


def assemble_archive(bundle, output):
    """Verify each part and the combined archive before any extraction."""
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    combined = hashlib.sha256()
    total = 0
    for part in manifest["parts"]:
        name = part["file"]
        if not re.fullmatch(r"[A-Za-z0-9._-]+\.part[0-9]{3}", name):
            raise ValueError("NapCat 分卷文件名无效")
        digest = hashlib.sha256()
        size = 0
        with (bundle / name).open("rb") as source:
            while block := source.read(1024 * 1024):
                output.write(block)
                digest.update(block)
                combined.update(block)
                size += len(block)
        if size != part["size"] or digest.hexdigest() != part["sha256"]:
            raise ValueError(f"NapCat 分卷损坏或下载不完整：{name}")
        total += size
    if total != manifest["size"] or combined.hexdigest() != manifest["sha256"]:
        raise ValueError("NapCat 完整压缩包校验失败")
    output.seek(0)
    return manifest


def validate_members(archive, destination):
    """Reject paths that could escape the installation directory on Windows."""
    root = destination.resolve()
    seen = set()
    for item in archive.infolist():
        name = item.filename.replace("\\", "/")
        path = PurePosixPath(name)
        if (path.is_absolute() or PureWindowsPath(name).drive or
                any(p in ("..", ".") or ":" in p or p.endswith((" ", "."))
                    for p in path.parts) or
                stat.S_ISLNK(item.external_attr >> 16)):
            raise ValueError("NapCat 压缩包包含不安全路径")
        target = (root / path).resolve()
        if not target.is_relative_to(root):
            raise ValueError("NapCat 解压路径越界")
        key = str(target).casefold()
        if key in seen:
            raise ValueError("NapCat 压缩包包含重复路径")
        seen.add(key)


def install_bundle(destination=ROOT / "napcat", bundle=BUNDLE):
    destination = Path(destination).resolve()
    bundle = Path(bundle)
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    marker = destination / ".qq-piggy-bundle.json"
    if destination.exists():
        if marker.is_file():
            installed = json.loads(marker.read_text(encoding="utf-8"))
            if installed.get("sha256") == manifest["sha256"] and all(
                    (destination / name).is_file() for name in REQUIRED):
                return destination
        raise RuntimeError("NapCat 目录已存在但不完整或不是本工具安装的。请先备份并移走该目录再试。")
    destination.parent.mkdir(parents=True, exist_ok=True)
    print("正在校验并解压仓库内的 NapCat，首次运行需要一些时间……", flush=True)
    with tempfile.TemporaryFile() as joined:
        manifest = assemble_archive(bundle, joined)
        with tempfile.TemporaryDirectory(prefix=".napcat-install-", dir=destination.parent) as temporary:
            extracted = Path(temporary) / "content"
            extracted.mkdir()
            with zipfile.ZipFile(joined) as archive:
                if sum(i.file_size for i in archive.infolist()) != manifest["unpacked_size"]:
                    raise ValueError("NapCat 解压大小与清单不一致")
                validate_members(archive, extracted)
                archive.extractall(extracted)
            if not all((extracted / name).is_file() for name in REQUIRED):
                raise ValueError("NapCat 压缩包缺少启动文件")
            (extracted / marker.name).write_text(json.dumps({
                "version": manifest["version"], "sha256": manifest["sha256"]
            }, indent=2) + "\n", encoding="utf-8")
            extracted.rename(destination)
    return destination


def initialize_runtime(runtime):
    runtime = Path(runtime)
    config_dir = runtime / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    config = config_dir / "webui.json"
    if not config.exists():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        settings = {"host": "127.0.0.1", "port": port,
                    "token": secrets.token_hex(24), "autoLoginAccount": "", "loginRate": 10}
        # Never replace an existing user's token or account configuration.
        with config.open("x", encoding="utf-8") as stream:
            json.dump(settings, stream, indent=2)
    return json.loads(config.read_text(encoding="utf-8-sig"))


def prepare_environment(c):
    node = Path(c["napcat_node"]).resolve()
    entry = Path(c["napcat_entry"]).resolve()
    if node == (ROOT / "napcat/node.exe").resolve() and entry == (ROOT / "napcat/index.js").resolve():
        install_bundle()
    elif not node.is_file() or not entry.is_file():
        raise RuntimeError("自定义 NapCat 路径不存在；使用内置版本时请保留配置模板中的默认路径")
    return initialize_runtime(c["napcat_runtime"])


if __name__ == "__main__":
    install_bundle()
    initialize_runtime(ROOT / "runtime")
    print("NapCat 已从仓库解压，本机配置已生成；没有启动 QQ 或执行登录。")
