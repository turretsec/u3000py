# Thinkware U3000: TCP Control Protocol Reference

This documents the reverse-engineered protocol `u3000py` is built on. Everything marked **confirmed** has been tested against real hardware or traced directly in the decompiled Android app's source (`CommandConnector.kt`, `CommandData.kt`, `MessageID.kt`, `MessageParamKey.kt`, `Status.kt`). Anything else is marked **unconfirmed** explicitly.

For the unauthenticated arbitrary-file-write finding (`PUT_FILE`) and the other two CVE findings, see [`disclosure-thinkware-u3000`](https://github.com/turretsec/disclosure-thinkware-u3000).

## Architecture

Two separate TCP connections, both required simultaneously:

| Channel | Port | Purpose |
|---|---|---|
| Command | 7878 | JSON request/response, all control messages |
| Data | 8787 | Raw binary stream, file transfer only |

No TLS, no authentication, on either socket.

**Confirmed connection order matters**: the data socket must be opened *before any traffic at all* on the command socket, including before `START_SESSION`. Opening it later (e.g. only right before `GET_FILE`) causes a download to hang with zero network activity.

## Wire format

Request: `{"token": <int>, "msg_id": <int>, ...extra fields}`
Response: `{"rval": <int>, "msg_id": <int>, ...extra fields}`. `rval >= 0` is success.

**The command socket is not strict request/response.** The camera can push an unsolicited `NOTIFICATION` (`msg_id` 7) at any point, independent of whatever was just requested. Confirmed directly: one arrived between a `PUT_FILE` request and the next unrelated request. Any client implementation needs to correlate responses by `msg_id`, not just "the next thing that arrives."

**Multi-JSON framing**: responses are occasionally not delimited by anything except adjacent `}{`, parse with something like `json.JSONDecoder().raw_decode()` in a loop, not a single `json.loads()`.

## Session handshake

Confirmed minimum sequence to reach a working read-only session:

1. Open data socket (port 8787)
2. Open command socket (port 7878)
3. `START_SESSION` (257) -> response `param` is the session token; use it as `token` in every subsequent message
4. `SET_CLNT_INFO` (261): `{"param": "<client ip>", "type": "TCP"}`
5. `APP_CONNECT` (2052)

This is sufficient for all `GET_STATUS` calls and `LS`.

## Browse mode

`GET_FILE` and `MAKE_THUMBNAIL` both **confirmed** to require an additional mode transition beyond the base handshake. Without it, both hang until timeout while the camera is actively recording. `LS` does **not** need this.

6. `APP_SWITCH_TO_MAIN` (2054)
7. *(brief delay)*
8. `APP_SWITCH_TO_THUMB` (2058)
9. `SET_CLNT_INFO` (261) again, the second call is load-bearing, not redundant; without it the camera's recording state doesn't actually change

After this, `GET_STATUS "system"` should show `rec_status: "stopped"`.

**Unconfirmed**: whether re-entering browse mode is safe/necessary before a *second* file operation in the same session, or whether it's idempotent. Current implementation treats it as idempotent (skips re-running it) without having tested that assumption directly.

## File transfer

### GET_FILE (1285)
Request: `{"param": "<absolute path>", "fetch_size": 0, "offset": 0}`. Response includes `size` (total bytes). Actual content streams over the **data socket**: read in a loop until the running total equals `size`; a single `recv()` call only returns whatever has arrived so far, not the whole file.

### PUT_FILE (1286)
Request: `{"param": "<absolute path>", "offset": 0, "size": <int>, "md5sum": "<hex>"}`. Bytes are then written to the data socket. Confirmed via real hardware test: **no path validation**: see the separate disclosure doc. Not exposed as a public method in this library for that reason.

### Completion notifications
`NOTIFICATION` (msg_id 7) with `type: "get_file_complete"` / `"put_file_complete"` arrives asynchronously, separate from the immediate ack. For `PUT_FILE`, confirmed to include `bytes received` and `md5sum`, useful as an integrity check, not currently surfaced anywhere except `ThinkLinkClient._notifications`.

## Filesystem

```
/tmp/SD0/cont_rec/    REC_YYYYMMDD_HHMMSS_F.MP4 / _R.MP4: confirmed via LS
/tmp/SD0/evt_rec/     event clips: path unconfirmed, not independently verified
/tmp/SD0/parking_rec/ parking clips: path unconfirmed
/tmp/SD0/manual_rec/  manual recordings: path unconfirmed
/tmp/                 real system directory: confirmed to contain wpa_supplicant.conf,
                      shell scripts, and other live system files (see disclosure doc)
```

`LS` response shape (confirmed, differs from earlier assumptions): `{"listing": [{"<filename>": "<timestamp>"}, ...]}`: a list of single-key dicts, not a flat list of names. The timestamp is **not** identical to the recording-start time embedded in the filename itself (observed off by several seconds; likely segment-close vs. segment-start time).

## GET_STATUS (2050) param strings: confirmed response shapes

| param | shape |
|---|---|
| `device` | `[{"liveview_url":...},{"micom_ver":...},{"channel_num":...},{"preview_ch":...},{"support_thumb":"support"\|"not_support"},{"support_drivingdata":...}]` |
| `system` | `[{"power":...},{"sdcard":...},{"rec_status":"recording"\|"stopped"},{"rtsp":"on"\|"off"},{"lang":[...]}]` |
| `space` | `[{"free":<KB>},{"total":<KB>}]` |
| `gps` | `[{"conn":...},{"sens":...},{"time":...},{"speed":...},{"altitude":...},{"hdop":...}]` |
| `wifi_info` | `[{"ssid":...},{"password":<plaintext>},{"mac":...}]`: unauthenticated plaintext password, separate disclosure item |
| `liveview` | `[{"rec_status":"continuous"},{"voltage":"12.3 v"},{"speed":"1 mph"},{"date_time":"2026.06.18 21:17:24"},{"gps":"connected"},{"mic":"off"}]`: telemetry/overlay data, **not** RTSP connection info despite the name (this was directly tested as a hypothesis and ruled out) |
| `hotspot_info` | `[{"list_cnt": 1}]`: confirmed same count-only shape as the old `filelist;normal` pattern. Does not return the actual hotspot SSID/password; mechanism for that is unconfirmed. |
| `curr_ssid` | Confirmed on hardware: `{"type": "unknown", "param": -1}`: the camera's standard "don't recognize this status string" fallback (see note below). Either firmware-version skew from the app source this was pulled from, or genuinely not implemented on this unit. |
| `modem_info` | Confirmed on hardware: `{"type": "modem_info", "param": -1}`: the type IS recognized (unlike `curr_ssid`/`parking_event`/`state_history`), but reports no data. Consistent with this unit having no cellular modem. |
| `parking_event` | Confirmed on hardware: `{"type": "unknown", "param": -1}`: same fallback as `curr_ssid`. |
| `state_history;<N>` | Confirmed on hardware: `{"type": "unknown", "param": -1}`: same fallback as `curr_ssid`. Possibly related to the plaintext `state_history.txt` file noted in the filesystem layout, but unconfirmed. |

**Note on `{"type": "unknown", "param": -1}`**: this is the camera's generic fast-path response when it doesn't recognize a `GET_STATUS`/`SET_STATUS` param string at all. Confirmed to return near-instantly rather than doing real work. Seen for `curr_ssid`, `parking_event`, `state_history`, and (per the very first exploration session) `etc` and a raw `rec_status` param. Distinct from `modem_info`'s response, where the type IS echoed back correctly but the data itself is `-1`. That's the firmware recognizing the category and reporting "nothing here," not "I don't know what you mean."

## SET_STATUS (2049) param strings: confirmed from source

These are write commands; the literal strings come from the app's `Status.kt`. Where a value needs a parameter, the app builds it as `"<prefix>;<value>"` or `"<prefix>;<value1>,<value2>"`. Exact concatenation pattern noted per row.

| Action | param string |
|---|---|
| RTSP on / off | `rtsp;on` / `rtsp;off`: **ack succeeds, effect unconfirmed** (see Open Questions) |
| Switch preview channel | `preview_front` / `preview_rear`: confirmed working, round-tripped via `device` info |
| Audio recording on/off | `voice_rec;on` / `voice_rec;off` |
| Reset GPS | `gps_reset` |
| Reset ADAS | `adas_reset` |
| Reset settings to factory default | `cfg_init` |
| Full system reset | `system_reset` |
| Format SD card | `format` |
| Delete file | `delfile_index;<N>`: **N's meaning unconfirmed**, see Open Questions |
| Set clock | `set_time;<value>`: **ISO 8601 confirmed NOT to work**, see Open Questions |
| Set camera's own WiFi credentials | `wifi_set;<ssid>,<password>` |
| Add hotspot entry | `hotspot_add;<ssid>,<password>` |
| Delete hotspot entry | `hotspot_del;<ssid>,<password>` |
| Rename hotspot entry | `hotspot_rename;<index>,<ssid>,<password>` |
| Connect to hotspot by index | `hotspot_index;<index>` |
| Provisioning (language/timezone/locale) | param `provisioning`, plus extra fields `lng`, `tz`, `local_id` in the same request |
| Delete a saved access point | `ap_del;<index>` |
| Delete all saved access points | `ap_all_del` |
| Reset modem/IoT subsystem | `iot_reset`: note, the real `ResetModemCommand` class sends this literal string, not anything modem-named; vendor naming inconsistency, not ours |
| Switch WiFi mode | `wifi_mode;ap` / `wifi_mode;sta` / `wifi_mode;off`: **highest-risk method in the library**: changing this while connected over the network it affects will likely disconnect the session immediately. Not tested in this session for that reason. |
| Toggle front-only recording | `front_only;on` / `front_only;off`: **the `on`/`off` values are NOT independently confirmed**, only inferred from every other toggle in this protocol using that convention. Wire format and msg_id are confirmed; the accepted values are a reasonable guess, not a verified fact. |
| Toggle dual-channel resolution | `dual_resolution;on` / `dual_resolution;off`: same caveat as front-only above |
| Apply pending config (`CONFIG_SET`) | `cfg_set;`: confirmed to exist (`SetConfigCommand`), no parameters, purpose/trigger context not investigated further (low information value found in source) |

## Dedicated-msg_id WiFi commands (not SET_STATUS)

These have their own `msg_id` rather than going through 2049/2050:

| Action | msg_id | param |
|---|---|---|
| Get AP info | 2070 (`AP_INFO`) | `"ap_info"` |
| Connect to AP | 2071 (`AP_CONNECT`) | `"SSID=<ssid>,pwd=<password>;"` |
| Get scan results | 2072 (`SCAN_INFO`) | `"scan_info"` |
| Connect to scanned network | 2073 (`SCAN_CONNECT`) | `"SSID=<ssid>,pwd=<password>;"` |

**Unconfirmed**: the functional difference between `AP_CONNECT` and `SCAN_CONNECT`, and between either of those and `wifi_set;` (SET_STATUS). All three change which network the camera joins; source doesn't make the distinction obvious, and it hasn't been tested on hardware.

## Open questions (tracked, not silently dropped)

- **RTSP on/off**: command acks succeed, but no confirmed proof the live stream itself starts or stops. `GET_STATUS "system"` doesn't reflect it (the official app doesn't check it either, it trusts the ack). A raw TCP probe of port 554 stayed open regardless of state. `GET_STATUS "liveview"` was a real hypothesis for "maybe it returns connection details", tested directly, ruled out (it's telemetry, not connection info). A live VLC test failed to connect. Root cause not found. Low priority: nothing else in the library depends on it.
- **`AP_INFO`/`SCAN_INFO`**: both fail with `rval -23` consistently (same code each time, not random) while the camera is in normal STA mode. Read as "a real prerequisite or mode requirement not yet found" rather than fundamentally unknowable. Same shape as the make_thumbnail/db_lock mysteries that turned out to need browse mode.
- **`delete_file`'s index**: confirmed wire format, not confirmed what numbering scheme `index` refers to.
- **`set_sync_time`'s date format**: confirmed NOT to work with an ISO 8601 string (`"2026-06-19T15:30:00"`). The command acked successfully (`rval >= 0`) but the camera's clock did not change at all afterward. Rules out ISO 8601 specifically; correct format still unknown.
- **Thumbnail retrieval**: `MAKE_THUMBNAIL` (confirmed working, requires browse mode) doesn't return image bytes directly. The real app follows it with a `GET_FILE` call, implying thumbnails land somewhere retrievable (likely the `THUMBNAIL/` directory noted in the filesystem layout), but the exact path convention hasn't been confirmed.
- **`evt_rec`/`parking_rec`/`manual_rec` paths**: carried over from an earlier, unverified source; only `cont_rec` has been confirmed via `LS` on real hardware.
- **`set_dual_resolution`/`set_front_only`'s `on`/`off` values**: same verification problem as the `rtsp` question. There's no `GET_STATUS` field that reflects resolution/front-only mode back, so even a clean `rval >= 0` wouldn't prove the guessed values are right. Not tested for that reason; needs a plan for *how* to verify (e.g. checking actual recorded file resolution) before testing blindly.
- **`set_wifi_mode`**: wire format confirmed from source, but deliberately never tested on hardware. Real risk of losing network access to the bench unit. Untested by choice, not by oversight.

## Confirmed negative results (settled, not open)

- **DB_LOCK/DB_UNLOCK does NOT free up after entering browse mode.** Confirmed to fail with `rval -23` both while actively recording AND after browse mode entry with `rec_status: "stopped"`. Something other than simply "the active recording process" holds this lock. Browse mode itself may hold it (e.g. for its own thumbnail/file-list access), or it may be a more general-purpose lock than originally assumed. The exception for this code was renamed from `DbLockedError` to `ResourceBusyError` after the same code also turned up from the unrelated `AP_INFO` command, confirming `-23` isn't specific to database locking.
