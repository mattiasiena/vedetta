# Vedetta

A network monitor with a web dashboard. It finds the devices on a network, measures how they respond, raises an alert when something goes wrong and lets you keep the network in order.

It runs on your own computer, and the same dashboard is used in two ways:

- **At home.** A Python program watches the network the computer is connected to and keeps names, events and history in a database.
- **From anywhere.** A small server with a sign-in page, to see and manage your own network when you are not at home. It is optional, and you host it yourself.

![The dashboard: on the left the network drawn like a metro map, with a camera marked as losing packets; on the right the camera's latency over the last ten minutes](docs/home.png)

The devices in the picture are invented.

## Watch your network

It works on Windows, without administrator rights. You need [Node.js](https://nodejs.org) 22 or later and [uv](https://docs.astral.sh/uv/), which installs Python and the libraries.

```
npm install
npm run live
```

Then open http://127.0.0.1:8321. The first time on a network the program asks for confirmation. **Only watch a network that is yours or that you have permission to scan.**

It watches while it is running, also with the dashboard closed. To stop it press Ctrl+C.

- Devices found by the very first search are considered yours. From then on, every new one is marked as unknown until you give it a name.
- Only the router and the Internet connection raise alerts at first. Turn on alerts for the other devices that should always work.
- Data stays on the computer, in the `.vedetta` folder of the user, one database for each network.

## See it from anywhere

The computer at home connects to a server of yours, and the dashboard asks for a name and a password. You do not open any port on the router.

On the server, create the account and start it. `--url` is the public address of the site. HTTPS comes from the service or the proxy in front of it.

```
npm install
npm run build:hub
uv run --project server vedetta-hub user anna
uv run --project server vedetta-hub run --url https://vedetta.example.com --host 0.0.0.0
```

At home, link the network once. After that `npm run live` is enough.

```
npm run live -- --hub https://vedetta.example.com
```

`npm run live -- --no-hub` removes the link. To try everything on one computer, use `npm run hub` and `--hub http://127.0.0.1:8400`.

- **What the server keeps.** Accounts, sessions and the names of the linked networks. Devices, events and history stay at home: they pass through the server only while someone signed in has the dashboard open.
- **Passwords** are stored with scrypt, session and network keys as SHA-256 hashes. After 10 wrong passwords an account waits 15 minutes.
- **Each user sees only their own networks.** The server checks at every request, and closes open dashboards when a password changes.
- **There is no sign-up page yet.** Accounts are created on the server with the command above, which also changes a password.

## What it does

- **Map.** Each line is a group of devices connected to the same router, switch or access point. A double line is Wi-Fi, a solid one is a cable or an unknown connection.
- **Alerts.** A watched device is reported as down after three lost pings in a row, and as back after two answers.
- **Root cause.** When an access point goes down there is one alert, for the access point. The devices behind it are marked as isolated, not as broken.
- **Slow or unreliable devices.** Latency is compared with what is usual for that device, and packet loss is measured on the last 20 pings.
- **Who comes and goes.** Phones and laptops can leave without raising an alert.
- **Managing devices.** Give a device a name, a type and a group, such as a person or a room. Say which switch or access point it is connected to, and the map and the alerts follow.
- **Turning on and forgetting.** A computer that is off can be turned on over the network (Wake-on-LAN), if it is set up for it. A device you no longer own can be forgotten, with its history.
- **Settings pages.** If a router, a printer or another device has its own web page, the dashboard links to it.
- **History.** Latency and lost packets over the last 10 minutes, hour or 24 hours.

## How the network is read

| Problem | Solution |
|---|---|
| Some devices never answer pings | They are found and followed with ARP, so the dashboard knows they are there but not how fast they are |
| Resting phones skip many answers | A device without alerts has left only after three minutes of silence |
| Constant pings keep phones awake | Watched devices are checked every 2 seconds, the others every 10 |
| Addresses change | A device is recognised by its MAC address, not by its IP |
| A laptop moves between networks, often with the same addresses | The router's MAC address says which network it is. On any other network the program pauses |
| Any website open in the browser can try to reach a local program | Requests that do not come from the dashboard are refused, and the program listens only on this computer |

Names come from the router, and manufacturers from the MAC address registry included in the `netaddr` library. The program pings `1.1.1.1` to check the Internet connection and sends nothing else outside the network, unless you link it to a server.

**Limits.** It cannot block a device: only the router can, and the dashboard links to its page. It does not know which switch or access point a device is connected to, so everything hangs from the router until you say otherwise: finding out takes SNMP or the access point's own data. The type of a device is a guess and can be corrected. IPv6 is not supported. The ten-minute chart starts again when the program restarts.

## How it is made

The dashboard is TypeScript, React and Vite. The map and the chart are SVG, drawn without a chart library. The program is Python with FastAPI, a WebSocket and SQLite.

```
src/
  model/network.ts        The contract: devices, events, history, and what a data source must do
  live/liveSource.ts      Reads the network, through the program at home or the online server
  ui/                     Map, chart, details, events and device list
server/vedetta/
  windows.py              Ping, ARP, Wake-on-LAN, web pages and network details
  identify.py             Manufacturer and type of a device
  monitor.py              Turns pings into states and alerts
  history.py, store.py    Measurements grouped by time, and the database
  service.py              Searches, checks, saves and updates the dashboard
  api.py, guard.py        What the dashboard can ask, and who is allowed to ask
  link.py                 The connection from home to the online server
  hub/                    The online server: accounts, sign-in, and passing requests to the right home
server/tests/             Tests on a fake network, with the alert rules as examples in monitor-cases.json
```

The dashboard only knows `NetworkSource`, defined in `model/network.ts`, so the same code works at home and through the online server.

| Command | What it does |
|---|---|
| `npm run live` | The program that watches the network, with its dashboard |
| `npm run dev` | The dashboard reloaded at every change, for development. It needs `npm run live` running |
| `npm run hub` | The online server, on this computer |
| `npm test` | Dashboard tests |
| `npm run test:server` | Program tests, on a fake network |
| `npm run build` | Creates the home dashboard in `dist-live` |
| `npm run build:hub` | Creates the online dashboard in `dist-hub` |
