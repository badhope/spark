"""CLI command group: workspace plugins (manifest, install, trust, enable)."""

from __future__ import annotations

from pathlib import Path

import typer

from spark.errors import ConfigError, PluginError

plugins_app = typer.Typer(help="工作区插件（清单/校验/安装/卸载/启用/停用）", no_args_is_help=True)

@plugins_app.command("list", help="列出 .spark/plugins 下的插件与清单状态")
def plugins_list_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    config: Path | None = typer.Option(None, "--config"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    from spark.plugins import record_to_dict, scan_plugins

    records = scan_plugins(workdir.resolve())
    enabled = _enabled_plugin_names(config)
    if json_output:
        import json

        payload = [
            {**record_to_dict(record), "enabled": record.name in enabled}
            for record in records
        ]
        typer.echo(json.dumps(payload, ensure_ascii=False))
        return
    if not records:
        typer.echo("没有插件。")
        return
    for record in records:
        version = record.manifest.version if record.manifest else "-"
        status = record.error or "ok"
        active = "enabled" if record.name in enabled else "-"
        sig = record.signature_status or "-"
        typer.echo(f"{record.name}\t{version}\t{status}\t{active}\t{sig}\t{record.path}")


@plugins_app.command("validate", help="校验一个插件目录或 manifest")
def plugins_validate_cmd(
    source: Path = typer.Argument(..., help="插件目录或 spark-plugin.json"),
    require_entry: bool = typer.Option(True, "--require-entry/--no-require-entry"),
) -> None:
    from spark.plugins import validate_plugin

    try:
        manifest = validate_plugin(source, require_entry=require_entry)
    except PluginError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"✓ {manifest.name} {manifest.version}")
    if manifest.permissions:
        typer.echo("  permissions: " + ", ".join(manifest.permissions))
    if manifest.tools:
        typer.echo(f"  tools: {len(manifest.tools)}")
    if manifest.hooks:
        typer.echo(f"  hooks: {len(manifest.hooks)}")


@plugins_app.command("install", help="从本地目录安装插件（复制到 .spark/plugins）")
def plugins_install_cmd(
    source: Path = typer.Argument(..., help="插件目录"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    force: bool = typer.Option(False, "--force", help="已存在时备份旧版本再安装"),
) -> None:
    from spark.plugins import install_local

    try:
        record = install_local(source, workdir.resolve(), force=force)
    except PluginError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"✓ {record.name} -> {record.path}")


@plugins_app.command("search", help="在插件市场索引中搜索（--registry 或 SPARK_PLUGIN_REGISTRY）")
def plugins_search_cmd(
    query: str = typer.Argument("", help="搜索词；留空列出全部"),
    registry: str = typer.Option("", "--registry", help="市场索引 URL 或本地 JSON"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    import json

    from spark.plugins import search_registry

    try:
        entries = search_registry(query, registry or None)
    except PluginError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    if json_output:
        typer.echo(
            json.dumps([entry.model_dump() for entry in entries], ensure_ascii=False)
        )
        return
    if not entries:
        typer.echo("没有匹配的插件。")
        return
    for entry in entries:
        typer.echo(f"{entry.name}\t{entry.version}\t{entry.description}\t{entry.url}")


@plugins_app.command("updates", help="检查已安装插件在市场中是否有新版本")
def plugins_updates_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    registry: str = typer.Option("", "--registry", help="市场索引 URL 或本地 JSON"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    import json

    from spark.plugins import check_updates

    try:
        updates = check_updates(workdir.resolve(), registry or None)
    except PluginError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    if json_output:
        typer.echo(
            json.dumps(
                [item.__dict__ for item in updates], ensure_ascii=False
            )
        )
        return
    if not updates:
        typer.echo("所有已安装插件都是最新版本。")
        return
    for item in updates:
        typer.echo(f"{item.name}\t{item.installed} -> {item.available}\t{item.url}")


@plugins_app.command("upgrade", help="从市场索引升级指定插件")
def plugins_upgrade_cmd(
    name: str = typer.Argument(..., help="插件 name"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    registry: str = typer.Option("", "--registry", help="市场索引 URL 或本地 JSON"),
) -> None:
    from spark.plugins import upgrade_from_registry

    try:
        record = upgrade_from_registry(name, workdir.resolve(), source=registry or None)
    except PluginError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"✓ {record.name} {record.manifest.version if record.manifest else ''} -> {record.path}")


@plugins_app.command("install-registry", help="按市场索引中的名称安装插件")
def plugins_install_registry_cmd(
    name: str = typer.Argument(..., help="插件 name"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    registry: str = typer.Option("", "--registry", help="市场索引 URL 或本地 JSON"),
    force: bool = typer.Option(False, "--force", help="已存在时备份旧版本再安装"),
) -> None:
    from spark.plugins import install_from_registry

    try:
        record = install_from_registry(
            name, workdir.resolve(), source=registry or None, force=force
        )
    except PluginError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"✓ {record.name} -> {record.path}")


@plugins_app.command("install-bundle", help="按市场索引中的插件包一次安装多个插件")
def plugins_install_bundle_cmd(
    name: str = typer.Argument(..., help="插件包 name"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    registry: str = typer.Option("", "--registry", help="市场索引 URL 或本地 JSON"),
    force: bool = typer.Option(False, "--force", help="已存在时备份旧版本再安装"),
) -> None:
    from spark.plugins import install_bundle

    try:
        records = install_bundle(
            name, workdir.resolve(), source=registry or None, force=force
        )
    except PluginError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    for record in records:
        typer.echo(f"✓ {record.name} -> {record.path}")


@plugins_app.command("install-official", help="安装 official 插件包")
def plugins_install_official_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    registry: str = typer.Option("", "--registry", help="市场索引 URL 或本地 JSON"),
    force: bool = typer.Option(False, "--force"),
) -> None:
    from spark.plugins import install_bundle

    try:
        records = install_bundle(
            "official", workdir.resolve(), source=registry or None, force=force
        )
    except PluginError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    for record in records:
        typer.echo(f"✓ {record.name} -> {record.path}")
    typer.echo("插件包已安装；每个插件仍可单独 spark plugins disable <name>。")


@plugins_app.command("install-git", help="从 git 仓库克隆并安装插件（仅 https/ssh 网络地址）")
def plugins_install_git_cmd(
    url: str = typer.Argument(..., help="git 地址"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    ref: str = typer.Option("", "--ref", help="分支/标签"),
    subdir: str = typer.Option("", "--subdir", help="插件在仓库内的子目录"),
    force: bool = typer.Option(False, "--force", help="已存在时备份旧版本再安装"),
) -> None:
    from spark.plugins import install_git

    try:
        record = install_git(
            url, workdir.resolve(), ref=ref, subdir=subdir, force=force
        )
    except PluginError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"✓ {record.name} -> {record.path}")


@plugins_app.command("remove", help="卸载插件（移动到 .spark/plugins/.trash）")
def plugins_remove_cmd(
    name: str = typer.Argument(..., help="插件 name"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
) -> None:
    from spark.plugins import remove_plugin

    try:
        target = remove_plugin(name, workdir.resolve())
    except PluginError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"✓ {name} -> {target}")


@plugins_app.command("verify", help="校验插件清单签名状态（本地信任库/撤销列表）")
def plugins_verify_cmd(
    source: Path = typer.Argument(..., help="插件目录或 spark-plugin.json"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    from spark.plugin_trust import verify_manifest
    from spark.plugins import validate_plugin

    try:
        manifest = validate_plugin(source, require_entry=False)
        root = source if source.is_dir() else source.parent
        status, error = verify_manifest(manifest, root=root)
    except Exception as exc:  # noqa: BLE001
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    if json_output:
        import json

        typer.echo(json.dumps({"name": manifest.name, "status": status, "error": error, "key_id": manifest.key_id}, ensure_ascii=False))
        return
    mark = "✓" if status == "signed" else "!"
    typer.echo(f"{mark} {manifest.name} {manifest.version}: {status}")
    if error:
        typer.echo(f"  {error}", err=status in {"invalid", "revoked", "untrusted"})


@plugins_app.command("trust", help="信任一个插件签名公钥（Ed25519 raw 32 bytes, base64）")
def plugins_trust_cmd(
    key_id: str = typer.Argument(..., help="本地信任 id，例如 publisher-name-2026"),
    public_key: str = typer.Argument(..., help="base64 公钥；也可用 @file 读取"),
) -> None:
    from spark.plugin_trust import trust_key

    if public_key.startswith("@"):
        public_key = Path(public_key[1:]).read_text(encoding="utf-8").strip()
    try:
        trust_key(key_id, public_key)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"✓ trusted key {key_id}")


@plugins_app.command("revoke", help="撤销插件名或签名 key（本地撤销列表）")
def plugins_revoke_cmd(
    plugin: str = typer.Option("", "--plugin", help="插件 name"),
    key_id: str = typer.Option("", "--key-id", help="签名 key id"),
) -> None:
    from spark.plugin_trust import revoke

    try:
        revoke(plugin=plugin, key_id=key_id)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo("✓ revoked " + ", ".join(x for x in (plugin, key_id) if x))


@plugins_app.command("keygen", help="生成插件签名用 Ed25519 私钥，并打印可 trust 的公钥")
def plugins_keygen_cmd(
    out: Path = typer.Option(Path("plugin-signing-key.pem"), "--out"),
) -> None:
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    if out.exists():
        typer.echo(f"拒绝覆盖已有私钥: {out}", err=True)
        raise typer.Exit(2)
    key = Ed25519PrivateKey.generate()
    out.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    try:
        out.chmod(0o600)
    except OSError:
        pass
    public = base64.b64encode(
        key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    ).decode()
    typer.echo(f"private key: {out} (keep it offline; never commit it)")
    typer.echo(f"public key:  {public}")
    typer.echo("trust it with: spark plugins trust <key-id> " + public)


@plugins_app.command("sign", help="用 Ed25519 私钥给插件清单签名（原地写入 signature/key_id）")
def plugins_sign_cmd(
    source: Path = typer.Argument(..., help="插件目录或 spark-plugin.json"),
    key: Path = typer.Option(..., "--key", help="PKCS8 PEM 私钥"),
    key_id: str = typer.Option(..., "--key-id", help="与 trust 时一致的 key id"),
    publisher: str = typer.Option("", "--publisher"),
) -> None:
    import base64
    import json

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from spark.plugin_trust import canonical_payload, package_digest

    manifest_path = source / "spark-plugin.json" if source.is_dir() else source
    if not manifest_path.is_file():
        typer.echo(f"清单不存在: {manifest_path}", err=True)
        raise typer.Exit(2)
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        typer.echo("清单必须是 JSON object", err=True)
        raise typer.Exit(2)
    private = serialization.load_pem_private_key(key.read_bytes(), password=None)
    if not isinstance(private, Ed25519PrivateKey):
        typer.echo("私钥必须是 Ed25519", err=True)
        raise typer.Exit(2)
    from spark.plugins import PluginManifest

    raw["key_id"] = key_id
    if publisher:
        raw["publisher"] = publisher
    raw.pop("signature", None)
    # A manifest-only signature is not a code signature. Bind every shipped
    # file except the manifest so replacing entry.py invalidates the package.
    raw["artifact_sha256"] = package_digest(manifest_path.parent)
    # Sign the *normalised* manifest, because verification parses it back into
    # PluginManifest (which fills defaults). Signing raw JSON would fail as soon
    # as a default field was absent from the file.
    manifest = PluginManifest.model_validate(raw)
    normalized = manifest.model_dump(mode="json")
    signature = private.sign(canonical_payload(normalized))
    normalized["signature"] = base64.b64encode(signature).decode()
    manifest_path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    typer.echo(f"✓ signed {normalized.get('name')} with {key_id}")


def _enabled_plugin_names(config: Path | None = None) -> set[str]:
    import tomlkit

    from spark.config import default_home

    path = config or (default_home() / "config.toml")
    if not path.exists():
        return set()
    try:
        doc = tomlkit.parse(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - listing must not fail on a broken config
        return set()
    plugins = doc.get("plugins")
    if plugins is None or not hasattr(plugins, "get"):
        return set()
    names = plugins.get("enabled")
    if not isinstance(names, list):
        return set()
    return {str(item) for item in names}


def _set_plugin_enabled(name: str, enabled: bool, config: Path | None) -> Path:
    """Reuse the same config writer as the Web plugin toggle."""
    from spark.plugins import set_plugin_enabled

    return set_plugin_enabled(name, enabled, path=config)


@plugins_app.command("enable", help="启用插件 hooks/tools（写入全局 config.toml 的 plugins.enabled）")
def plugins_enable_cmd(
    name: str = typer.Argument(..., help="插件 name"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    config: Path | None = typer.Option(None, "--config"),
) -> None:
    from spark.plugins import scan_plugins

    if name not in {record.name for record in scan_plugins(workdir.resolve())}:
        typer.echo(f"插件未安装：{name}（先运行 spark plugins install）", err=True)
        raise typer.Exit(2)
    try:
        path = _set_plugin_enabled(name, True, config)
    except ConfigError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"✓ 已启用 {name} -> {path}")
    typer.echo("提示：插件需声明 hooks 权限，重启会话后生效。")


@plugins_app.command("disable", help="停用插件 hooks/tools（从全局 config.toml 的 plugins.enabled 移除）")
def plugins_disable_cmd(
    name: str = typer.Argument(..., help="插件 name"),
    config: Path | None = typer.Option(None, "--config"),
) -> None:
    try:
        path = _set_plugin_enabled(name, False, config)
    except ConfigError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"✓ 已停用 {name} -> {path}")



__all__ = ["plugins_app"]
