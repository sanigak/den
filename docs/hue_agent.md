# Hue Bluetooth light agent

Doc ID `hue_agent`

This optional Windows agent receives power and brightness commands from
Den for up to eight explicitly mapped bulbs. It operates independently of
the [PC listeners](den_agent.md). Bluetooth bulb addresses stay on the PC.
Den does not need a Hue Bridge for this path.

**Compatibility is unverified on real hardware.** A phone controlling a bulb
does not establish that Windows can pair with it or that its firmware accepts
the Bluetooth characteristics below. Test one bulb of each model first.
Do not reset working lights or remove them from the Hue app to run this test.
Stop if pairing requires disturbing the existing setup.

## Running

Choose a Windows PC in range of the bulbs and enrolled in the household
Tailscale network. Use the signed-in user's account. The PC must be awake
and the agent running to deliver a command.

1. Start with a bulb you can identify and [pair with Windows](https://support.microsoft.com/en-us/windows/pair-a-bluetooth-device-in-windows-2be7b51f-6ae9-b757-a3b9-95ee40c3e242).
   Confirm its Bluetooth address in the paired device information. A bulb's
   printed serial number and its Zigbee address are separate identifiers.
2. Store a private UTF-8 JSON file **outside the repository**, for example
   `%LOCALAPPDATA%\DenHue\lights.json`. Limit access to its owner. Use one
   unique key and Bluetooth address per light. These values are synthetic.

```json
{
  "desk": "12:34:56:78:9A:BC"
}
```

From the repository root, check the file offline with Python 3.14. This
prints the count and performs no Bluetooth or network operations.

```powershell
$map = Join-Path $env:LOCALAPPDATA 'DenHue\lights.json'
python -B scripts/hue_agent.py --map $map
```

For live use, install [Bleak](https://pypi.org/project/bleak/3.1.0/) in a
separate user environment. Keep it out of the Den service environment.
The last command below reads one paired bulb without changing its settings
or contacting Den.

```powershell
$venv = Join-Path $env:LOCALAPPDATA 'DenHue\venv'
py -3.14 -m venv $venv
$python = Join-Path $venv 'Scripts\python.exe'
& $python -m pip install bleak==3.1.0
& $python -B scripts/hue_agent.py --map $map --read desk
```

Check that the result matches the expected bulb. When a light is off,
its brightness reading can reflect the previous setting.

To enable physical control, merge the following fields into the production
[secret file](configuration.md) and restart Den. Preserve the other fields.
Use stable IDs from the protected identity registry and the exact light
keys from the local map. Only the selected PC can request commands. Use
one controller at a time. The `home_assistant` and `home_bluetooth` settings
are mutually exclusive. A nonempty `home_admin_nodes` list is required.

```json
{
  "home_admin_nodes": ["example-admin-node"],
  "home_bluetooth": {
    "node": "example-light-node",
    "lights": ["desk"]
  }
}
```

The following switch authorizes real power and brightness changes on the
mapped bulbs. Replace the origin with your trusted Den HTTPS address. A
single poll can execute a queued command. Add `--watch` for continuous
control. Run only one instance per controller.

```powershell
& $python -B scripts/hue_agent.py --map $map --control --origin https://den.example.invalid --watch
```

Use Ctrl+C to stop. The agent creates no scheduled tasks, opens no
listening port and accepts no remote shell instructions. Remove
`home_bluetooth` and restart Den to disable access centrally. Review pending
commands before changing the address mapped to a light key.

## Bluetooth

Each live operation first checks the configured address against Windows
pairing information. The agent never requests pairing or unpairing.
[Bleak's client](https://bleak.readthedocs.io/en/stable/api/client.html)
can perform Bluetooth discovery to locate that exact address. The agent
does not collect nearby device lists. Each operation targets one address
and closes its connection. The discovery timeout is five seconds, and
each light gets at most ten seconds of work or the remaining command time.

Only the power and brightness characteristics described in the
[HueBLE reference](https://hueble.readthedocs.io/en/latest/api/backend.html)
are used. Level zero sends power off. A positive level sends power on and
then brightness scaled to 254. Each write requests a response. Lights are
processed sequentially, so a scene can arrive visibly out of sync or expire
partway through. This agent does not send color or temperature commands.

## Delivery

Each poll or acknowledgment uses a fresh CSRF token and cookie from
`GET /control/hue/`, then a form POST to the same HTTPS path. The client
has a five-second socket timeout and follows no redirects. Each POST counts
toward the shared [write limit](security.md#persistent-state). A running
watch waits five seconds between completed polls and the next poll. It
backs off for 60 seconds on a poll connection failure, HTTP 429 or server
error. Other rejected polls or malformed replies stop the agent.

An empty queue returns 204. For a command, the agent validates the entire
set of levels before touching a light. An invalid map key or level fails
the whole command. The lifetime includes the poll delay. The agent starts
no new writes after expiry and never retries a command or acknowledgment.
Duplicate or older IDs in the same run stop the agent. Interrupted writes
can have taken effect. Check the physical lights before trying again.

| Result | Meaning |
| --- | --- |
| sent | Every requested Bluetooth write completed. This does not verify a bulb's visible output. |
| partial | Some writes completed and at least one lamp operation was incomplete. |
| failed | No write was confirmed. |

The acknowledgment conveys only the command ID and result. Den shows the
last successfully sent levels. Changes made from another controller can
leave these stale. Check the [protocol and limits](schema/hue_agent.csv).

## Verification

Run `python -B -m unittest discover -s scripts -p test_hue_agent.py`.
Tests use simulated radio, WinRT and HTTP responses. They cover consent,
map validation, pairing, reads, power, scaling, partial writes, expiry,
malformed commands, CSRF handling, throttling and duplicate IDs.
No Bluetooth packages, hardware or active Den service are needed.
