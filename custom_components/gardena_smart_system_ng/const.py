"""Constants for the Gardena Smart System integration."""

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "gardena_smart_system_ng"

CONF_CLIENT_ID = "client_id"
CONF_CLIENT_SECRET = "client_secret"
CONF_LOCATION_ID = "location_id"
CONF_API_TYPE = "api_type"

API_TYPE_GARDENA = "gardena"
API_TYPE_AUTOMOWER = "automower"

# ── Gardena polling intervals ──────────────────────────────────────
# The Husqvarna Gardena API allows ~10 000 requests/month (~333/day).
# With WebSocket connected, polls are just health-checks (device list sync).
# With WebSocket down, 5-min polling matches sensor hardware update rate
# and uses ~86% of budget at worst (full month without WS).
SCAN_INTERVAL = timedelta(minutes=5)
SCAN_INTERVAL_WS_CONNECTED = timedelta(hours=1)
RATE_LIMIT_COOLDOWN = timedelta(hours=1)

# ── Automower polling intervals ───────────────────────────────────
# The Automower API allows ~10 000 requests/month (separate budget).
# Same strategy: aggressive fallback, hourly health-check with WS.
AUTOMOWER_SCAN_INTERVAL = timedelta(minutes=5)
AUTOMOWER_SCAN_INTERVAL_WS_CONNECTED = timedelta(hours=1)
AUTOMOWER_RATE_LIMIT_COOLDOWN = timedelta(hours=1)

# Command throttle: token-bucket model.
# Steady-state: at most one command every MIN_COMMAND_INTERVAL_SECONDS — tokens
# refill at 1 per this interval. Burst: up to COMMAND_BURST_CAPACITY commands
# may be fired back-to-back (e.g. a user opening several irrigation valves in
# quick succession) before the throttle kicks in. This preserves the long-term
# API quota budget while not punishing legitimate bursts.
MIN_COMMAND_INTERVAL_SECONDS = 5
COMMAND_BURST_CAPACITY = 10

# WebSocket watchdog: if no message received for this long, consider the
# connection logically dead and trigger a reconnect. aiohttp's `heartbeat=30`
# (in `aiogardenasmart.websocket`) already detects TCP-level connection
# death within ~60 s via WS protocol PING/PONG frames, so this watchdog is
# a SECOND-LEVEL safety net for "TCP alive but app silent" — i.e. cases
# where the Gardena server has logically forgotten about us.
#
# History:
#   300 s → killed healthy WS every 6 min on quiet gardens (issue #18,
#           ~240 reconnects/day, ~70 % of monthly REST budget burned).
#   1800 s → reduced to ~48 reconnects/day, but quiet gardens still saw
#            the watchdog trip on schedule (issue #20).
#   14400 s (current) → see below.
#
# `_last_message_time` only advances on application-level messages from the
# Gardena server. aiohttp's PING/PONG is handled internally and does NOT
# surface as a message, so on a low-activity garden (no state changes, no
# server-side `WEBSOCKET_PING`) the timestamp doesn't update at all even
# though the connection is healthy. There is no documented Husqvarna SLA
# for `WEBSOCKET_PING` cadence, and field reports show idle windows well
# past 30 min.
#
# 4 h is a deliberately conservative second-level safety net: it survives
# any plausible quiet-garden idle period while still catching the rare
# edge case where aiohttp's own heartbeat machinery misbehaves (library
# bug, broken proxy, etc.) before the WS-connected hourly REST health-
# check would notice via stale data.
WS_WATCHDOG_TIMEOUT_SECONDS = 14400
WS_WATCHDOG_CHECK_INTERVAL = timedelta(seconds=60)

# Husqvarna enforces a server-side 2-hour maximum duration on WebSocket
# connections (to allow load balancing). The aiogardenasmart library treats the
# resulting server-sent CLOSE frame as a normal (non-error) exit, so the
# coordinator never receives on_error and _ws_connected stays True
# indefinitely. A proactive reconnect shortly before the limit avoids that
# silent gap entirely.
WS_MAX_SESSION_SECONDS = 6900  # 1 h 55 min — 5-minute buffer before 2 h limit

# WebSocket handshake kill-switch: after this many consecutive 4xx handshake
# rejections (403 / 410 / 429) the WS subsystem is suspended for
# WS_KILL_SWITCH_COOLDOWN. This protects the REST rate-limit budget when the
# server is persistently rejecting signed WS URLs — typically a symptom of an
# account-level block no amount of client retry logic can recover from.
# Reset only when an actual device update is received (confirming the stream
# is healthy), not on the synchronous ws_connect() returning.
WS_HANDSHAKE_DENIAL_THRESHOLD = 5
WS_KILL_SWITCH_COOLDOWN = timedelta(hours=1)
WS_HANDSHAKE_DENIAL_STATUSES = frozenset({403, 410, 429})

# Rate-limit reset: require this many consecutive successful polls before
# clearing the _rate_limit_hits counter. Without this, a single successful
# response resets the backoff ladder — so a persistent rate-limit scenario
# produces a saw-tooth pattern of #1 → #2 → … → #6 → reset → #1 → … rather
# than holding at the maximum backoff.
RATE_LIMIT_RESET_SUCCESS_THRESHOLD = 3

# WebSocket repair-issue threshold: only surface a HA repair notification once
# the WS has failed this many times in a row. A single transient drop (which
# auto-reconnects in seconds) would otherwise create visible noise for users
# — see issue #17. This threshold aligns with the first cooldown step in
# `_WS_COOLDOWN_SCHEDULE`, so the issue appears together with the first user-
# visible slowdown rather than on every micro-blip.
WS_REPAIR_ISSUE_THRESHOLD = 3

# ── API budget tracking ──────────────────────────────────────────
API_BUDGET_MONTHLY = 10_000
STORAGE_VERSION_API_BUDGET = 1
BUDGET_SAVE_DELAY_SECONDS = 60

# ── Rate-limit state persistence ─────────────────────────────────
# `_rate_limit_hits`, `_ws_handshake_denials`, and `_ws_kill_switch_until` were
# in-memory only — they were lost every time the coordinator was rebuilt
# (config-entry setup retry on UpdateFailed, HA restart). That made the kill-
# switch effectively unreachable while the integration was stuck in a setup-
# retry loop, because each retry started the counters from zero. Persisting
# the state via Store so it survives both restarts and setup retries.
STORAGE_VERSION_RATE_LIMIT_STATE = 1
RATE_LIMIT_STATE_SAVE_DELAY_SECONDS = 5

# ── Persistent application-block detector ────────────────────────
# When the rate-limit ladder keeps firing AND no successful poll has happened
# for a long time, the Husqvarna Application is almost certainly server-side
# blocked. Surface the existing husqvarna_application_blocked Repair issue so
# the user knows to rotate the Application — there is nothing client-side
# retry logic can do at that point.
APPLICATION_BLOCKED_RATE_LIMIT_THRESHOLD = 10
APPLICATION_BLOCKED_NO_SUCCESS_HOURS = 24
# Auto-stop safety threshold: once less than this percentage of the monthly
# budget is left, the coordinator stops making polls/WS fetches and rejects
# commands until the calendar month rolls over (or the user creates a fresh
# Husqvarna application). 5 % of 10 000 = 500 requests headroom — enough to
# absorb a normal day's activity without being tripped.
API_BUDGET_STOP_PERCENT = 5.0

# ── Options flow defaults ─────────────────────────────────────────
OPT_DEFAULT_WATERING_MINUTES = "default_watering_minutes"
OPT_DEFAULT_SOCKET_MINUTES = "default_socket_minutes"
OPT_POLL_INTERVAL_MINUTES = "poll_interval_minutes"
OPT_START_MOWING_DURATION_MINUTES = "start_mowing_duration_minutes"
DEFAULT_WATERING_MINUTES = 60
DEFAULT_SOCKET_MINUTES = 60
# Sileno's battery typically runs ~60 min per session; anything beyond ~2 h is
# effectively "until the mower itself decides to dock." 120 min covers the
# typical session with a small margin and matches what most users want when
# they press the Lovelace "Start" button.
DEFAULT_START_MOWING_DURATION_MINUTES = 120

# ── Command-timeout recovery & retry ─────────────────────────────
# When a command fails with a client-side timeout / 502 / 503 / 504, the
# request may or may not have been processed server-side. The Gardena API
# pushes a state update via WebSocket the moment the device acknowledges the
# command, so after each attempt the integration waits up to
# COMMAND_POLL_AFTER_TIMEOUT_SECONDS (checking the cached coordinator state
# every COMMAND_POLL_INTERVAL_SECONDS) before retrying. Polling reads the
# in-memory coordinator only — no extra REST calls are made.
#
# If the device still has not reached the expected state, the command is
# re-sent — up to COMMAND_RETRY_ATTEMPTS times total. Mower/valve/socket
# commands are idempotent (START_DONT_OVERRIDE on a mowing mower is a no-op,
# PARK_* on a parked mower is a no-op), so retrying is safe even when the
# first call actually landed server-side. This survives the transient
# Gardena-gateway overload that hits at the top of the hour when many users'
# schedules fire at once. Worst-case wall time is ~45 s (3 x 15 s polls);
# typical case is sub-second when the first call succeeds.
COMMAND_RETRY_ATTEMPTS = 3
COMMAND_POLL_AFTER_TIMEOUT_SECONDS = 15.0
COMMAND_POLL_INTERVAL_SECONDS = 1.0

# ── Local WebSocket access (GARDENA smart Gateway) ───────────────
# Optional second channel: a direct WebSocket to the GARDENA smart Gateway
# (websocketd, port 8443) via the official `gardena-smart-local-api` library.
# When enabled AND reachable, local state pushes take PRECEDENCE over the cloud
# WebSocket (lower latency, works during a cloud/internet outage) and commands
# are routed LOCAL-FIRST, falling back to the cloud command path only when the
# local channel is unavailable or the local send is not acknowledged.
#
# The gateway's websocketd service must be enabled once via shell on the gateway
# itself (touch /etc/enable-websocketd + restart firewall + start websocketd) —
# the integration cannot do this. The config flow only asks for host + password.
# Paired device identities can optionally bootstrap an irrigation-only LAN session.
OPT_LOCAL_ONLY = "local_irrigation_only"
OPT_LOCAL_INVENTORY = "local_irrigation_inventory"
OPT_LOCAL_ENABLE = "local_enable"
OPT_LOCAL_HOST = "local_host"
OPT_LOCAL_PASSWORD = "local_password"  # option key, not a secret value
OPT_LOCAL_PORT = "local_port"
DEFAULT_LOCAL_PORT = 8443
# Password = first 8 characters of the gateway's device id (printed on the
# underside); the websocketd Basic-Auth checks only the password, not the user.
LOCAL_PASSWORD_LENGTH = 8
# Cloud device serials are the SGTIN96 EPC serial of the local device id, zero-
# padded to 8 digits — e.g. local `3034F8EE901E…` → serial 4756 → "00004756".
# This is how a local device is matched to its existing cloud-side entities.
LOCAL_SERIAL_PAD_WIDTH = 8
# Local reconnect ladder (seconds). The gateway is on the LAN, so reconnects are
# cheap and carry no API-budget cost (unlike the cloud WS) — retry briskly.
LOCAL_RECONNECT_SCHEDULE = (1, 2, 5, 10, 30, 60)
# Local command acknowledgement timeout. The gateway replies with a Reply frame
# (matching request_id) within well under a second on the LAN; if no ack arrives
# in this window the local send is considered failed and the cloud path is used.
LOCAL_COMMAND_ACK_TIMEOUT_SECONDS = 5.0

# ── MQTT bridge options ──────────────────────────────────────────
OPT_MQTT_ENABLE = "mqtt_enable"
OPT_MQTT_TOPIC_PREFIX = "mqtt_topic_prefix"
OPT_MQTT_PUBLISH_STATES = "mqtt_publish_states"
OPT_MQTT_SUBSCRIBE_COMMANDS = "mqtt_subscribe_commands"
DEFAULT_MQTT_TOPIC_PREFIX = "gardena"
DEFAULT_POLL_INTERVAL_GARDENA = 5
DEFAULT_POLL_INTERVAL_AUTOMOWER = 5
MIN_POLL_INTERVAL = 5
MAX_POLL_INTERVAL = 1440

GARDENA_PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.VALVE,
    Platform.SWITCH,
    Platform.LAWN_MOWER,
    Platform.EVENT,
]

AUTOMOWER_PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.LAWN_MOWER,
    Platform.SWITCH,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.DEVICE_TRACKER,
    Platform.CALENDAR,
    Platform.EVENT,
    Platform.BUTTON,
]

# Keep PLATFORMS as the union for backward compat during migration
PLATFORMS = list(set(GARDENA_PLATFORMS + AUTOMOWER_PLATFORMS))
