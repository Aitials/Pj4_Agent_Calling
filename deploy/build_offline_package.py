"""组装离线部署包：复制 compose / web / env 模板 / 脚本，导出并压缩镜像，生成 SHA256SUMS 与总压缩包。

用法（仓库根目录执行）：
    python deploy/build_offline_package.py --tag v1.0.0
前置条件：
    - front/dist 已构建（cd front && npm run build）
    - 本机 Docker 已有 aicc-app:<tag> 及中间件镜像 mysql:8.0 / postgres:16 / redis:7-alpine / nginx:1.27-alpine
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import shutil
import subprocess
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIDDLEWARE_IMAGES = [
    "mysql:8.0",
    "postgres:16",
    "redis:7-alpine",
    "nginx:1.27-alpine",
]


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    print("$", " ".join(cmd))
    return subprocess.run(cmd, check=True, **kwargs)


def image_exists(name: str) -> bool:
    res = subprocess.run(
        ["docker", "image", "inspect", name],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return res.returncode == 0


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def gzip_file(src: Path, dst: Path, compresslevel: int = 6) -> None:
    with src.open("rb") as f_in, gzip.open(dst, "wb", compresslevel=compresslevel) as f_out:
        shutil.copyfileobj(f_in, f_out, length=1024 * 1024)
    src.unlink()


def save_images(images: list[str], out_file: Path, tmp_tar: Path) -> None:
    if tmp_tar.exists():
        tmp_tar.unlink()
    run(["docker", "save", "-o", str(tmp_tar), *images], stdout=subprocess.DEVNULL)
    print(f"  gzip -> {out_file.name} ...")
    gzip_file(tmp_tar, out_file)


def main() -> int:
    parser = argparse.ArgumentParser(description="组装 aicc 离线部署包")
    parser.add_argument("--tag", default="v1.0.0", help="版本号（默认 v1.0.0）")
    parser.add_argument("--out", default="release", help="输出根目录（默认 release）")
    parser.add_argument("--skip-archive", action="store_true", help="不生成最外层 tar.gz")
    args = parser.parse_args()
    tag = args.tag
    app_image = f"aicc-app:{tag}"

    front_dist = ROOT / "front" / "dist"
    if not (front_dist / "index.html").is_file():
        print(f"[错误] 未找到 {front_dist / 'index.html'}，请先在 front 执行 npm run build")
        return 1

    required = [app_image, *MIDDLEWARE_IMAGES]
    missing = [name for name in required if not image_exists(name)]
    if missing:
        print("[错误] 本机缺少镜像：" + "、".join(missing))
        print("请先构建/拉取后再运行本脚本")
        return 1

    out_root = (ROOT / args.out).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    pkg = out_root / f"aicc-deploy-{tag}"
    if pkg.exists():
        shutil.rmtree(pkg)
    (pkg / "images").mkdir(parents=True)
    (pkg / "web" / "nginx").mkdir(parents=True)
    (pkg / "env").mkdir(parents=True)

    # 1) 复制部署文件
    compose_text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    if tag != "v1.0.0":
        compose_text = compose_text.replace(":-v1.0.0}", f":-{tag}}}")
    # 离线包只使用已 docker load 的镜像，去掉 build 配置并展开 YAML 锚点，避免离线环境尝试构建
    import yaml  # PyYAML（项目依赖已带）

    compose_data = yaml.safe_load(compose_text)
    compose_data.pop("x-app-base", None)
    for svc in (compose_data.get("services") or {}).values():
        if isinstance(svc, dict):
            svc.pop("build", None)
    compose_text = yaml.safe_dump(compose_data, allow_unicode=True, sort_keys=False)
    (pkg / "docker-compose.yml").write_text(compose_text, encoding="utf-8", newline="\n")

    shutil.copy2(ROOT / "deploy" / "nginx" / "default.conf", pkg / "web" / "nginx" / "default.conf")
    shutil.copytree(front_dist, pkg / "web" / "dist")
    shutil.copy2(ROOT / ".env.example", pkg / "env" / ".env.example")
    for script_name in ("deploy.sh", "start.sh", "close.sh"):
        shutil.copy2(ROOT / "deploy" / script_name, pkg / script_name)
        (pkg / script_name).write_bytes((pkg / script_name).read_bytes().replace(b"\r\n", b"\n"))
    deploy_doc = (ROOT / "deploy" / "DEPLOY.md").read_text(encoding="utf-8")
    if tag != "v1.0.0":
        deploy_doc = deploy_doc.replace("v1.0.0", tag)
    (pkg / "DEPLOY.md").write_text(deploy_doc, encoding="utf-8", newline="\n")

    # 2) 导出镜像
    print("[1/3] 导出自建业务镜像...")
    save_images([app_image], pkg / "images" / f"aicc-app_{tag}.tar.gz", pkg / "images" / "tmp-app.tar")
    print("[2/3] 导出中间件镜像...")
    save_images(MIDDLEWARE_IMAGES, pkg / "images" / f"aicc-middleware_{tag}.tar.gz", pkg / "images" / "tmp-middleware.tar")

    # 3) SHA256SUMS（相对包根目录，sha256sum -c 可用）
    print("[3/3] 生成 SHA256SUMS 与总压缩包...")
    lines = []
    for path in sorted(p for p in pkg.rglob("*") if p.is_file()):
        rel = path.relative_to(pkg).as_posix()
        lines.append(f"{sha256_file(path)}  {rel}")
    (pkg / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    print("\n部署包已生成：", pkg)
    total = 0
    for path in sorted(p for p in pkg.rglob("*") if p.is_file()):
        size = path.stat().st_size
        total += size
        print(f"  {path.relative_to(pkg).as_posix():48s} {size / 1024 / 1024:8.2f} MB")
    print(f"  合计：{total / 1024 / 1024:.2f} MB")

    if not args.skip_archive:
        archive = out_root / f"aicc-deploy-{tag}.tar.gz"
        if archive.exists():
            archive.unlink()

        def _filter(info: tarfile.TarInfo) -> tarfile.TarInfo:
            # 部署/启停脚本保留可执行位
            if info.name.rsplit("/", 1)[-1] in ("deploy.sh", "start.sh", "close.sh"):
                info.mode = 0o755
            return info

        with tarfile.open(archive, "w:gz", compresslevel=1) as tar:
            tar.add(pkg, arcname=pkg.name, filter=_filter)
        print(f"\n总压缩包：{archive}（{archive.stat().st_size / 1024 / 1024:.2f} MB）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
