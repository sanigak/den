# Home Assistant connection

Doc ID `home_assistant`

## Setup

The connection is optional. Only production loads the `home_assistant` object
from the protected [Den secret file](configuration.md). Leave it absent to
disable the connection. Development, staging and the LAN worker do not
activate it. The client contacts no devices during configuration checks.

1. Pair the lights and contact sensor in the Hue app. Add the Hue Bridge
   through the [Home Assistant Hue integration](https://www.home-assistant.io/integrations/hue/).
   Check the devices and scenes in Home Assistant before giving Den access.
2. In Home Assistant, record only the entity IDs needed by this household.
   Review the targets of each scene or light group. One scene can affect
   devices outside the list of individually controllable lights.
3. Use a dedicated Home Assistant account with the least access needed.
   Create a long-lived access token under its profile’s Security tab as
   described in the [REST API documentation](https://contributors.home-assistant.io/core/internals/rest-api/).
   The token can grant broader access than Den's list. Protect and rotate it
   separately. Keep it out of source, command lines, browsers and logs.
4. Merge the following fields into the existing protected JSON file. Replace
   all sample values, including the placeholder for an enrolled administrator
   node ID. Preserve the existing Django secret and other fields. At least
   one Home Control administrator is required when connecting Home Assistant.
   Restart Den after changes. An invalid production connection configuration
   prevents startup.

```json
{
  "home_admin_nodes": ["example-node"],
  "home_assistant": {
    "origin": "https://192.168.50.20:8123",
    "token": "replace-in-private-file",
    "lights": {"desk": "light.study_lamp"},
    "scenes": {"evening": "scene.warm_evening"},
    "sensors": {
      "door": "binary_sensor.front",
      "phone": "person.demo",
      "night": "sun.sun"
    }
  }
}
```

Use an exact IPv4 address in a private home network or `127.0.0.1` with an
explicit port. HTTPS requires a trusted certificate that covers that IP
address. Prefer HTTPS across the network. HTTP sends credentials in clear
text. Reserve it for loopback or a network where you accept that risk.
Hostnames, public addresses, embedded credentials and trailing slashes are
rejected. For complete limits see [the connection schema](schema/home_assistant.csv).

## Adapter

`HomeAssistant(config)` takes the nested connection object. It exposes
read-only copies of the `lights`, `scenes` and `sensors` maps. The keys on
the left are Den's stable device names. An unconfigured key cannot address
another entity. Changes to the source dictionary after construction have
no effect. Configuration errors raise `ValueError`.

| Operation | Behavior |
| --- | --- |
| `set_light(key, on, brightness=None)` | Call light.turn_on or light.turn_off. Optional whole percent brightness applies only when switching on. |
| `activate_scene(key)` | Call [scene.turn_on](https://www.home-assistant.io/integrations/scene/) for one configured scene. |
| `read_light(key)` | Return an on/off flag and the approximate brightness percentage. An off light or absent or zero brightness yields a null level. |
| `read_sensor(key)` | Return a single boolean for the configured sensor. |

A [binary sensor](https://www.home-assistant.io/integrations/binary_sensor/)
returns true for `on` and false for `off`. For a door this means open and
closed. A [person](https://www.home-assistant.io/integrations/person/) or
[device tracker](https://www.home-assistant.io/integrations/device_tracker/)
returns true for `home` and false for `not_home` or another zone. Coordinates,
zone names and other attributes never leave the adapter. The
[Sun integration](https://www.home-assistant.io/integrations/sun/) supplies
`sun.sun`. It returns true below the horizon and false above it.
Unknown or unavailable readings raise an error. Do not turn a missing reading
into an arrival, departure or door event. A poll observes the current state
and can miss an opening that ends between polls.

## Transport

Each operation sends a single authenticated request through the Python
standard library. The client reads only the selected entity or posts a
fixed service command. It uses no proxy, redirects, automatic retries or
device discovery. The socket timeout is three seconds per blocking operation,
so it is not an overall time limit. The maximum JSON response is 128 KiB.
The response to a service command is discarded after validation. Success
means Home Assistant accepted the action. Check actual device state separately.

An invalid command, a failed connection, an unexpected status or a malformed
response raises `HomeAssistantError` with a fixed message. Check current
device state before retrying a failed command because it may have executed.
The adapter stores no sensor history and writes no logs.

## Verification

From the repository root run `python -B -m unittest infonet.myapp.test_home_assistant`.
Tests replace both HTTP and HTTPS connections with in-memory sockets. No
Home Assistant account, live hardware or database is needed.
