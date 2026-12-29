# Local Hue Bridge

Doc ID `bridge`

## Setup

Den can control a Hue Bridge directly over the home network using the
[local Hue API v2](https://developers.meethue.com/new-hue-api/). The bridge
keeps its existing lights and scenes. No additional Bluetooth pairing,
Home Assistant service or remote Hue account credential is required.

Use [the private pairing tool](pair_hue.md) to check the address, confirm
the bridge certificate, request a key and choose resources. Give each
selected resource a stable short key. Use the **light**, **scene** or
**contact** ID from the v2 catalog. A physical device ID is different from
the contact service ID. Verify each scene in the Hue app. A scene can
affect lights outside Den's individually mapped set and changes to that
scene in Hue change what Den will recall.

The production [secret file](configuration.md) accepts a `hue_bridge`
object with `origin`, `fingerprint`, `key`, `lights`, `scenes` and `sensors`.
Use the selected configuration from the pairing tool and preserve other
required settings. At least one approved `home_admin_nodes` entry is
required. Only one lighting controller can be configured. Restart Den
after changing the protected configuration. Development, staging and LAN
workers ignore the live bridge setting.

The application key may grant more access than the selected devices.
Keep it in protected private files outside the repository. Never include
it in command arguments, screenshots, logs or support requests.

## Certificate

`probe(origin)` connects to the exact private IPv4 address over TLS and
returns the lowercase SHA-256 fingerprint of the server's DER certificate.
It sends no HTTP request. The initial probe observes the presented
certificate without proving which device owns it. Confirm the IP with
the household's Hue configuration and verify the fingerprint against an
independently trusted copy when available. Pair only on a trusted network.

Every subsequent connection, including pairing, authenticates the peer by
comparing its full certificate fingerprint with the approved pin before
sending HTTP data. Pinning replaces public certificate authority and DNS
hostname validation for this private IP connection. HTTP cannot silently
reconnect after the check. If a certificate changes, investigate the change
and verify the bridge again before updating its fingerprint.

`pair(origin, fingerprint)` submits one `POST /api` with the application
identifier `den#home`. The physical link button authorizes issuance. Only
a successful response yields the application key. The adapter never falls
back to HTTP. See [aiohue's pairing protocol](https://github.com/home-assistant-libs/aiohue/blob/main/aiohue/util.py).

## Adapter

`HueBridge(config)` validates the nested settings and freezes the selected
resource maps without contacting the network. See [the schema](schema/bridge.csv)
for limits. Invalid settings raise `ValueError`. Setup can use empty maps
to call `list_resources()`, which returns three dictionaries keyed by
resource ID with printable names. Contact names can come from the owning
device. Selection is separate from discovery.

| Method | Effect |
| --- | --- |
| `read_light(key)` | Read one light's on/off state and rounded brightness percent. An off light or absent or zero level yields a null percentage. |
| `set_light(key, on, brightness=None)` | Switch one light. Optionally set an integer brightness of 1 to 100 percent when switching on. |
| `discover_lights()` | Read light names, room assignments and Zigbee connectivity without changing access. |
| `read_look(key)` | Capture power, last dimming level and color or white temperature for restoration. |
| `set_look(key, *, on, brightness, xy=None, kelvin=None, duration=0)` | Set or restore one light with an optional transition in milliseconds. |
| `set_rgb(key, hex_color, brightness, duration=0)` | Turn one light on at the requested color and brightness. |
| `activate_scene(key)` | Recall one stored scene with its Hue colors and brightness. |
| `read_sensor(key)` | Read one enabled contact. Open returns true and closed returns false. |

The client uses [the local bridge application key header](https://github.com/home-assistant-libs/aiohue/blob/main/aiohue/v2/__init__.py)
and fixed v2 resource paths. It makes one request per action, with a
three-second timeout per socket operation. It uses no redirects, proxies
or automatic retries. Errors use the shared `HomeAssistantError` type
with fixed messages. A failed write may have taken effect. Check the
lights before repeating a command. A successful reply confirms the bridge
accepted the action. A bulb without power might still fail to respond.

An absent [contact report](https://github.com/home-assistant-libs/aiohue/blob/main/aiohue/v2/models/contact.py)
or disabled sensor is unavailable. A poll observes only the current state
and can miss a short open-close cycle. The contact reports movement of
the door. Identifying a particular arrival also requires a separate
phone signal.

## Discovery

Discovery uses three read-only catalog requests. It joins
[room children](https://github.com/home-assistant-libs/aiohue/blob/main/aiohue/v2/models/room.py)
and [Zigbee connectivity](https://github.com/home-assistant-libs/aiohue/blob/main/aiohue/v2/models/zigbee_connectivity.py)
to each light through the owning device. Each result contains the light's
service ID, printable light and room labels, and a connection flag. Only
an explicit `connected` status counts as connected. Unassigned lights
remain visible. Conflicting memberships, duplicate light IDs or device
links and malformed references fail the lookup. Catalog data is a
snapshot and does not grant access to additional lights.

## Color

Capture uses a single [Hue light](https://github.com/home-assistant-libs/aiohue/blob/main/aiohue/v2/models/light.py)
read. Unlike the dashboard reading, this preserves the last dimming
level even when off. Brightness rounds to whole percentages with a
minimum of 1%. A [valid temperature](https://github.com/home-assistant-libs/aiohue/blob/main/aiohue/v2/models/feature.py)
from 153 to 500 mirek takes precedence. Divide one million by the mirek
value, round to whole kelvin and cap at 6500 K. A 153 mirek reading
therefore restores at 154 mirek. For other colors capture CIE xy
directly. Lights without either feature return null in both fields.
Unreadable dimming, invalid color data without a fallback, and streaming
mode prevent capture. A snapshot covers a static color and level only.
It cannot recreate an external animation, gradient or scene.

`set_look` accepts the four fields from `read_look`. It sends one
[light update](https://github.com/home-assistant-libs/aiohue/blob/main/aiohue/v2/controllers/lights.py)
with the exact requested power flag, brightness and transition. Restoring
an off lamp never sends an intermediate on command. Choose either xy or
a whole temperature from 2000 to 6500 K. Omit both to preserve color.
The transition lasts 0 to 30000 milliseconds. A successful response
acknowledges the request before a fade necessarily finishes.

`set_rgb` takes a six-digit hex color with a leading `#`. Pure black
has no chromaticity. Use the off command for darkness. The adapter
linearizes each channel, applies the [wide RGB D65 matrix](https://github.com/home-assistant/core/blob/dev/homeassistant/util/color.py)
and normalizes XYZ to xy. Points outside the common
[Hue gamut C triangle](https://github.com/dresden-elektronik/deconz-rest-plugin/issues/6192)
move to its closest edge. The three vertices are red (0.6915, 0.3083),
green (0.17, 0.7) and blue (0.1532, 0.0475). Brightness is independent.
Actual color varies by lamp and supported gamut. Each command targets
one configured light and makes no preliminary network request.

## Verification

Run `python -B -m unittest infonet.myapp.test_hue_bridge` from the source
root. Synthetic TLS sockets cover certificate changes before transmission,
button replies, bounded requests, malformed responses, resource selection,
scene recall, power, dimming, contact reports, discovery joins, snapshot
restoration, color conversion, transitions and invalid inputs. They do
not pair with a real bridge or validate installed firmware.
