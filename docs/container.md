# Without a screen

For a rented server, a small computer in a cupboard, or a container. The control panel in your browser is the screen.

## On a rented computer

```
python3 -m pip install git+https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager
XKPAL_SERVER_FOLDER=~/palworld python3 -m xkpal --no-window --control-panel
```

It asks for your agreement, and then shows a link. Open it and choose a password: that is the first account. After that, press **Install a new server** on the overview.

The browser warns once, because the certificate is the app's own. To start it with the computer, use `--at-boot on`.

## Many computers from one file

Servers, Setup file writes one from the server you look after: its settings, the rules of the world and the password players type. Each computer gets a new world and its own admin password. Then, on each of them:

```
python3 -m xkpal --setup outpost-setup.json --at-boot on
```

With the installed app on Windows it is `"xKiller Outpost.exe" --setup outpost-setup.json --at-boot on`, and the code of the program says if it worked: 0 or 1. `{computer}` and `{number}` in the folder and the name become the name of each computer and the number at its end. A computer that has a server already is left alone, and the same file counts only once, so a script may run it at every start.

## In Docker or Podman

```
docker compose -f packaging/container/compose.yaml up -d
docker compose -f packaging/container/compose.yaml logs
```

The link for the first account is in the log. Everything is kept in the volume `palworld`: the app, the server and the world. Stopping the container saves the world first, so give it two minutes: `docker stop -t 120`.

Docker 29.4.2 keeps SteamCMD offline, so the server does not install there. Update Docker to 29.4.3 or newer.

The image is for processors from Intel and AMD, because Palworld has no server for ARM.

## Pelican and Pterodactyl

The egg is [packaging/panels/pterodactyl.json](../packaging/panels/pterodactyl.json). Import it, make a server with it and give that server two ports: one for the game, one for the control panel. Type the second one into **Port of the control panel**, and `yes` into **Agreement**. About 10 GB of disk and 8 GB of memory are a good start. The console shows the link for the first account.

**Reinstall** gets the newest version. The world, the server and the settings stay. Needs version 3.7.0 or newer.

## AMP

AMP runs Palworld by itself, and this app works beside it: Servers, and then how the server is started. Only if you want the app in an instance of its own there is a template in [packaging/panels/amp](../packaging/panels/amp): put the files into a repository and add it under **Configuration**, **Instance Deployment**, **Configuration Repositories**. For Linux. It was never tried in a real AMP.

## Behind another web server

Add its address in the app under **Remote control**, **Reverse proxy**, so that the site knows each visitor and not only that web server. The site can also live below a path, such as `example.com/palworld`. The other web server takes the path away and says so in `X-Forwarded-Prefix`:

```nginx
location /palworld/ {
    proxy_pass https://127.0.0.1:8480/;
    proxy_ssl_verify off;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-Prefix /palworld;
    proxy_buffering off;
}
```

```caddy
handle_path /palworld/* {
    reverse_proxy https://127.0.0.1:8480 {
        header_up X-Forwarded-Prefix /palworld
        transport http {
            tls_insecure_skip_verify
        }
    }
}
```

Links in emails to customers and on Discord do not know that path. Give the site a name of its own if you need those.

## Choices

Words in the environment count at every start. Everything else is changed in the control panel.

| Name | What it does |
| --- | --- |
| `XKPAL_ACCEPT_AGREEMENT` | `yes` accepts the [agreement](../src/xkpal/assets/agreement.md) |
| `XKPAL_PANEL` | `on` opens the control panel |
| `XKPAL_PANEL_PORT` | its port, 8480 without a choice |
| `XKPAL_PANEL_NAME` | the name or the address you type to get there |
| `XKPAL_SERVER_FOLDER` | where the server is, or where it will be |
| `XKPAL_SERVER_PORT` | the port of the game, 8211 without a choice |
| `XKPAL_DATA` | where the app keeps its own files |
