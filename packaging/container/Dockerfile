# The app in a container, without a window. The control panel is its screen.
# Build it from the top folder: docker build -f packaging/container/Dockerfile -t xkiller-palworld .
FROM python:3.14-slim-trixie

# SteamCMD is a 32-bit program. The others are for pictures, and tini ends what the game leaves behind.
RUN apt-get update \
 && apt-get install -y --no-install-recommends lib32gcc-s1 ca-certificates tini libgl1 libegl1 libxkbcommon0 libdbus-1-3 libfontconfig1 \
 && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md LICENSE THIRD-PARTY.md COMMERCIAL-USE.md /app/
COPY src /app/src
RUN pip install --no-cache-dir /app && rm -rf /app

# Palworld does not want to run as root, and neither does this app.
RUN useradd --uid 1000 --create-home palworld && install -d -o palworld -g palworld /data
USER palworld
WORKDIR /data
VOLUME /data

ENV XKPAL_DATA=/data/app XKPAL_SERVER_FOLDER=/data/server XKPAL_PANEL=on PYTHONUNBUFFERED=1 QT_QPA_PLATFORM=offscreen
EXPOSE 8211/udp 8480/tcp
# The game saves the world before it ends. That can take longer than the ten seconds Docker waits.
STOPSIGNAL SIGTERM
ENTRYPOINT ["tini", "--", "python", "-m", "xkpal", "--no-window"]
