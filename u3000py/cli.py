"""Command-line interface for u3000py.

Every method that requires confirm=True in the library lives
in `admin` here, nowhere else.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import click

from .client import ThinkLinkClient
from .exceptions import ThinkLinkError
from .protocol import WifiMode
from .models import VideoCategory


def _run(host: str, action: Callable[[ThinkLinkClient], None]) -> None:
    try:
        with ThinkLinkClient(host) as cam:
            action(cam)
    except ThinkLinkError as e:
        click.echo(f"Error: {e}", err=True)
        raise SystemExit(1)


def _show(ctx: click.Context, getter: Callable[[ThinkLinkClient], Any]) -> None:
    _run(ctx.obj["host"], lambda cam: click.echo(getter(cam)))


def _show_json(ctx: click.Context, getter: Callable[[ThinkLinkClient], Any]) -> None:
    _run(ctx.obj["host"], lambda cam: click.echo(json.dumps(getter(cam), indent=2, default=str)))


def _confirm_or_abort(yes: bool, message: str) -> None:
    if not yes:
        click.confirm(message, abort=True)


@click.group()
@click.option(
    "--host", envvar="U3000PY_HOST", required=True,
    help="Camera IP address. Can also be set via U3000PY_HOST.",
)
@click.pass_context
def cli(ctx: click.Context, host: str) -> None:
    """u3000py: command-line client for the Thinkware U3000."""
    ctx.obj = {"host": host}


@cli.group()
def info() -> None:
    """Read-only status and diagnostic info."""


@cli.group()
def files() -> None:
    """Browse, list, and download recordings."""


@cli.group()
def config() -> None:
    """Camera configuration: channel, audio, rtsp, etc."""


@cli.group()
def wifi() -> None:
    """Hotspot and AP management that does NOT require confirm=True."""


@cli.group()
def db() -> None:
    """DB lock/unlock."""


@cli.group()
def admin() -> None:
    """Destructive or network-risky operations. Every command here
    requires either an interactive yes/no, or --yes to skip it."""


# ---- info ----

@info.command("device")
@click.pass_context
def info_device(ctx: click.Context) -> None:
    _show(ctx, lambda cam: cam.get_device_info())


@info.command("system")
@click.pass_context
def info_system(ctx: click.Context) -> None:
    _show(ctx, lambda cam: cam.get_system_status())


@info.command("space")
@click.pass_context
def info_space(ctx: click.Context) -> None:
    _show(ctx, lambda cam: cam.get_space_info())


@info.command("gps")
@click.pass_context
def info_gps(ctx: click.Context) -> None:
    _show(ctx, lambda cam: cam.get_gps_info())


@info.command("wifi")
@click.option("--reveal", is_flag=True, help="Show the real WiFi password instead of the redacted default.")
@click.pass_context
def info_wifi(ctx: click.Context, reveal: bool) -> None:
    def action(cam: ThinkLinkClient) -> None:
        w = cam.get_wifi_info()
        if reveal:
            click.echo(f"ssid={w.ssid!r} password={w.password!r} mac={w.mac!r}")
        else:
            click.echo(w)
    _run(ctx.obj["host"], action)


@info.command("liveview")
@click.pass_context
def info_liveview(ctx: click.Context) -> None:
    _show(ctx, lambda cam: cam.get_liveview_data())


@info.command("liveview-url")
@click.pass_context
def info_liveview_url(ctx: click.Context) -> None:
    """Doesn't need to connect, it's just a string built from --host."""
    click.echo(f"rtsp://{ctx.obj['host']}/live")


@info.command("hotspot")
@click.pass_context
def info_hotspot(ctx: click.Context) -> None:
    _show(ctx, lambda cam: cam.get_hotspot_info())


@info.command("current-ap")
@click.pass_context
def info_current_ap(ctx: click.Context) -> None:
    """Confirmed on hardware to return {"type": "unknown"} on this unit."""
    _show_json(ctx, lambda cam: cam.get_current_ap())


@info.command("ap")
@click.pass_context
def info_ap(ctx: click.Context) -> None:
    """Confirmed on hardware to fail with ResourceBusyError on this unit
    in normal STA mode. Prerequisite not yet found."""
    _show_json(ctx, lambda cam: cam.get_ap_info())


@info.command("wifi-scan")
@click.pass_context
def info_wifi_scan(ctx: click.Context) -> None:
    """Same caveat as `info ap`."""
    _show_json(ctx, lambda cam: cam.get_wifi_scan_info())


@info.command("modem")
@click.pass_context
def info_modem(ctx: click.Context) -> None:
    """Confirmed on hardware: type is recognized, data is empty --
    consistent with this unit having no cellular modem."""
    _show_json(ctx, lambda cam: cam.get_modem_info())


@info.command("parking-event")
@click.pass_context
def info_parking_event(ctx: click.Context) -> None:
    """Confirmed on hardware to return {"type": "unknown"} on this unit."""
    _show_json(ctx, lambda cam: cam.get_parking_event())


@info.command("state-history")
@click.option("--index", type=int, default=0, show_default=True)
@click.pass_context
def info_state_history(ctx: click.Context, index: int) -> None:
    """Confirmed on hardware to return {"type": "unknown"} on this unit."""
    _show_json(ctx, lambda cam: cam.get_state_history(index))


# ---- files ----

@files.command("ls")
@click.argument("path")
@click.pass_context
def files_ls(ctx: click.Context, path: str) -> None:
    def action(cam: ThinkLinkClient) -> None:
        for entry in cam.list_dir(path):
            click.echo(entry)
    _run(ctx.obj["host"], action)


@files.command("list")
@click.option(
    "--category", type=click.Choice([c.value for c in VideoCategory]),
    default=VideoCategory.CONTINUOUS.value, show_default=True,
)
@click.pass_context
def files_list(ctx: click.Context, category: str) -> None:
    def action(cam: ThinkLinkClient) -> None:
        for f in cam.list_files(VideoCategory(category)):
            click.echo(f)
    _run(ctx.obj["host"], action)


@files.command("download")
@click.argument("path", required=False)
@click.option("--dest", type=click.Path(), default=None, help="Local path to save to (defaults to the remote filename).")
@click.option("--latest", is_flag=True, help="Download the newest file in --category instead of a literal PATH.")
@click.option(
    "--category", type=click.Choice([c.value for c in VideoCategory]),
    default=VideoCategory.CONTINUOUS.value, show_default=True,
)
@click.pass_context
def files_download(ctx: click.Context, path: str | None, dest: str | None, latest: bool, category: str) -> None:
    if not latest and not path:
        raise click.UsageError("Provide PATH, or use --latest --category ...")

    def action(cam: ThinkLinkClient) -> None:
        nonlocal path
        if latest:
            matches = cam.list_files(VideoCategory(category))
            if not matches:
                click.echo("No files found in that category.", err=True)
                raise SystemExit(1)
            path = matches[-1].path

        target_dest = dest or Path(path).name
        with click.progressbar(length=100, label=f"Downloading {Path(path).name}") as bar:
            last = 0

            def progress(received: int, total: int) -> None:
                nonlocal last
                pct = int(received / total * 100)
                bar.update(pct - last)
                last = pct

            cam.download(path, dest=target_dest, progress=progress)
        click.echo(f"Saved to {target_dest}")

    _run(ctx.obj["host"], action)


@files.command("thumbnail")
@click.argument("path")
@click.pass_context
def files_thumbnail(ctx: click.Context, path: str) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.make_thumbnail(path)
        click.echo("Thumbnail requested. Retrieval path convention is not yet confirmed, see protocol docs.")
    _run(ctx.obj["host"], action)


# ---- config ----

@config.command("channel")
@click.option("--front/--rear", "front", default=True, show_default=True)
@click.pass_context
def config_channel(ctx: click.Context, front: bool) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.set_channel(front)
        click.echo(f"Channel set to {'front' if front else 'rear'}.")
    _run(ctx.obj["host"], action)


@config.command("audio")
@click.option("--on/--off", "enabled", required=True)
@click.pass_context
def config_audio(ctx: click.Context, enabled: bool) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.set_audio_recording(enabled)
        click.echo(f"Audio recording {'enabled' if enabled else 'disabled'}.")
    _run(ctx.obj["host"], action)


@config.command("rtsp")
@click.option("--on/--off", "enabled", required=True)
@click.pass_context
def config_rtsp(ctx: click.Context, enabled: bool) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.rtsp_on() if enabled else cam.rtsp_off()
        click.echo(
            f"rtsp_{'on' if enabled else 'off'} sent. NOTE: effect on the live "
            "stream is not independently confirmed, see protocol docs."
        )
    _run(ctx.obj["host"], action)


@config.command("sync-time")
@click.option("--time", "time_str", default=None, help="ISO 8601 datetime; defaults to now.")
@click.pass_context
def config_sync_time(ctx: click.Context, time_str: str | None) -> None:
    dt = datetime.fromisoformat(time_str) if time_str else datetime.now()

    def action(cam: ThinkLinkClient) -> None:
        cam.set_sync_time(dt)
        click.echo(
            f"Sent {dt.isoformat()}. NOTE: confirmed NOT to take effect with this "
            "format as of last hardware test, see protocol docs."
        )
    _run(ctx.obj["host"], action)


@config.command("dual-resolution")
@click.option("--on/--off", "enabled", required=True)
@click.pass_context
def config_dual_resolution(ctx: click.Context, enabled: bool) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.set_dual_resolution(enabled)
        click.echo("Sent. NOTE: on/off values are inferred by convention, not independently confirmed.")
    _run(ctx.obj["host"], action)


@config.command("front-only")
@click.option("--on/--off", "enabled", required=True)
@click.pass_context
def config_front_only(ctx: click.Context, enabled: bool) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.set_front_only(enabled)
        click.echo("Sent. NOTE: on/off values are inferred by convention, not independently confirmed.")
    _run(ctx.obj["host"], action)


@config.command("provisioning")
@click.option("--language", required=True)
@click.option("--timezone", required=True)
@click.option("--locale-id", required=True)
@click.pass_context
def config_provisioning(ctx: click.Context, language: str, timezone: str, locale_id: str) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.set_provisioning(language, timezone, locale_id)
        click.echo("Provisioning sent.")
    _run(ctx.obj["host"], action)


# ---- wifi (non-destructive) ----

@wifi.command("add-hotspot")
@click.argument("ssid")
@click.argument("password")
@click.pass_context
def wifi_add_hotspot(ctx: click.Context, ssid: str, password: str) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.add_hotspot(ssid, password)
        click.echo(f"Hotspot '{ssid}' added.")
    _run(ctx.obj["host"], action)


@wifi.command("delete-hotspot")
@click.argument("ssid")
@click.argument("password")
@click.pass_context
def wifi_delete_hotspot(ctx: click.Context, ssid: str, password: str) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.delete_hotspot(ssid, password)
        click.echo(f"Hotspot '{ssid}' deleted.")
    _run(ctx.obj["host"], action)


@wifi.command("rename-hotspot")
@click.argument("index", type=int)
@click.argument("ssid")
@click.argument("password")
@click.pass_context
def wifi_rename_hotspot(ctx: click.Context, index: int, ssid: str, password: str) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.rename_hotspot(index, ssid, password)
        click.echo("Hotspot renamed.")
    _run(ctx.obj["host"], action)


@wifi.command("delete-ap")
@click.argument("index", type=int)
@click.pass_context
def wifi_delete_ap(ctx: click.Context, index: int) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.delete_ap(index)
        click.echo(f"AP at index {index} deleted.")
    _run(ctx.obj["host"], action)


# ---- db ----

@db.command("lock")
@click.pass_context
def db_lock_cmd(ctx: click.Context) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.lock_db()
        click.echo("DB locked.")
    _run(ctx.obj["host"], action)


@db.command("unlock")
@click.pass_context
def db_unlock_cmd(ctx: click.Context) -> None:
    def action(cam: ThinkLinkClient) -> None:
        cam.unlock_db()
        click.echo("DB unlocked.")
    _run(ctx.obj["host"], action)


# ---- admin: 1:1 with every confirm=True-gated method in client.py ----

@admin.command("reset-settings")
@click.option("--yes", "-y", is_flag=True, help="Skip the confirmation prompt.")
@click.pass_context
def admin_reset_settings(ctx: click.Context, yes: bool) -> None:
    _confirm_or_abort(yes, "This resets ALL camera settings to factory defaults. Continue?")
    def action(cam: ThinkLinkClient) -> None:
        cam.reset_settings(confirm=True)
        click.echo("Settings reset.")
    _run(ctx.obj["host"], action)


@admin.command("reset-system")
@click.option("--yes", "-y", is_flag=True)
@click.pass_context
def admin_reset_system(ctx: click.Context, yes: bool) -> None:
    _confirm_or_abort(yes, "This performs a FULL SYSTEM RESET. Continue?")
    def action(cam: ThinkLinkClient) -> None:
        cam.reset_system(confirm=True)
        click.echo("System reset.")
    _run(ctx.obj["host"], action)


@admin.command("format")
@click.option("--yes", "-y", is_flag=True)
@click.pass_context
def admin_format(ctx: click.Context, yes: bool) -> None:
    _confirm_or_abort(yes, "This FORMATS THE SD CARD and ERASES ALL RECORDINGS. Continue?")
    def action(cam: ThinkLinkClient) -> None:
        cam.format_sdcard(confirm=True)
        click.echo("SD card formatted.")
    _run(ctx.obj["host"], action)


@admin.command("delete-file")
@click.argument("index", type=int)
@click.option("--yes", "-y", is_flag=True)
@click.pass_context
def admin_delete_file(ctx: click.Context, index: int, yes: bool) -> None:
    _confirm_or_abort(
        yes,
        f"This deletes file index {index}. NOTE: what 'index' refers to is "
        "unconfirmed, see protocol docs. Continue?",
    )
    def action(cam: ThinkLinkClient) -> None:
        cam.delete_file(index, confirm=True)
        click.echo("Delete sent.")
    _run(ctx.obj["host"], action)


@admin.command("connect-ap")
@click.argument("ssid")
@click.argument("password")
@click.option("--yes", "-y", is_flag=True)
@click.pass_context
def admin_connect_ap(ctx: click.Context, ssid: str, password: str, yes: bool) -> None:
    _confirm_or_abort(
        yes,
        f"This changes which network the camera connects to (to '{ssid}'). "
        "You may lose access to it immediately. Continue?",
    )
    def action(cam: ThinkLinkClient) -> None:
        cam.connect_to_ap(ssid, password, confirm=True)
        click.echo("Connect-to-AP sent.")
    _run(ctx.obj["host"], action)


@admin.command("connect-scan")
@click.argument("ssid")
@click.argument("password")
@click.option("--yes", "-y", is_flag=True)
@click.pass_context
def admin_connect_scan(ctx: click.Context, ssid: str, password: str, yes: bool) -> None:
    _confirm_or_abort(
        yes,
        f"This changes which network the camera connects to (to '{ssid}'). "
        "You may lose access to it immediately. Continue?",
    )
    def action(cam: ThinkLinkClient) -> None:
        cam.connect_to_scanned_network(ssid, password, confirm=True)
        click.echo("Connect-to-scanned-network sent.")
    _run(ctx.obj["host"], action)


@admin.command("set-wifi-credentials")
@click.argument("ssid")
@click.argument("password")
@click.option("--yes", "-y", is_flag=True)
@click.pass_context
def admin_set_wifi_credentials(ctx: click.Context, ssid: str, password: str, yes: bool) -> None:
    _confirm_or_abort(yes, "This changes the camera's own WiFi credentials. You may lose access to it. Continue?")
    def action(cam: ThinkLinkClient) -> None:
        cam.set_wifi_credentials(ssid, password, confirm=True)
        click.echo("WiFi credentials updated.")
    _run(ctx.obj["host"], action)


@admin.command("connect-hotspot")
@click.argument("index", type=int)
@click.option("--yes", "-y", is_flag=True)
@click.pass_context
def admin_connect_hotspot(ctx: click.Context, index: int, yes: bool) -> None:
    _confirm_or_abort(yes, "This changes the camera's active hotspot connection. Continue?")
    def action(cam: ThinkLinkClient) -> None:
        cam.connect_hotspot(index, confirm=True)
        click.echo("Hotspot connection changed.")
    _run(ctx.obj["host"], action)


@admin.command("delete-all-aps")
@click.option("--yes", "-y", is_flag=True)
@click.pass_context
def admin_delete_all_aps(ctx: click.Context, yes: bool) -> None:
    _confirm_or_abort(yes, "This deletes EVERY saved access point. Continue?")
    def action(cam: ThinkLinkClient) -> None:
        cam.delete_all_aps(confirm=True)
        click.echo("All saved APs deleted.")
    _run(ctx.obj["host"], action)


@admin.command("set-wifi-mode")
@click.argument("mode", type=click.Choice([m.value for m in WifiMode]))
@click.option("--yes", "-y", is_flag=True)
@click.pass_context
def admin_set_wifi_mode(ctx: click.Context, mode: str, yes: bool) -> None:
    _confirm_or_abort(
        yes,
        f"This changes the camera's WiFi mode to '{mode}' and may disconnect "
        "your current session IMMEDIATELY. Continue?",
    )
    def action(cam: ThinkLinkClient) -> None:
        cam.set_wifi_mode(WifiMode(mode), confirm=True)
        click.echo("WiFi mode changed.")
    _run(ctx.obj["host"], action)


@admin.command("reset-modem")
@click.option("--yes", "-y", is_flag=True)
@click.pass_context
def admin_reset_modem(ctx: click.Context, yes: bool) -> None:
    _confirm_or_abort(yes, "This resets the device's IoT/modem subsystem. Continue?")
    def action(cam: ThinkLinkClient) -> None:
        cam.reset_modem(confirm=True)
        click.echo("Modem/IoT subsystem reset.")
    _run(ctx.obj["host"], action)