#!/bin/bash
# Build AirPlay 2 support: nqptp (timing helper, runs as a service) + shairport-sync built with
# --with-airplay-2, installed to /opt/shairport-ap2 so the distro's AirPlay 1 build stays as a fallback.
# Open House uses it when AIRPLAY_VERSION=auto (the default) finds /opt/shairport-ap2/bin/shairport-sync.
#
# The two must speak the same shared-memory version (SMI): nqptp 1.2.9 <-> shairport-sync 5.8.x both
# use SMI 11. Bump them together.
set -euxo pipefail
NQPTP_TAG=${NQPTP_TAG:-1.2.9}
SPS_TAG=${SPS_TAG:-5.8.1}
export DEBIAN_FRONTEND=noninteractive
sudo apt-get update -q
sudo apt-get install -y -q --no-install-recommends build-essential git autoconf automake libtool pkg-config \
  libpopt-dev libconfig-dev libasound2-dev libavahi-client-dev libssl-dev libsoxr-dev libplist-dev \
  libplist-utils libsodium-dev libavutil-dev libavcodec-dev libavformat-dev uuid-dev libgcrypt20-dev xxd \
  avahi-daemon
mkdir -p ~/src && cd ~/src
[ -d nqptp ] || git clone -q https://github.com/mikebrady/nqptp.git
(cd nqptp && git fetch -q --tags && git checkout -q "$NQPTP_TAG" && autoreconf -fi \
  && ./configure --with-systemd-startup && make -j"$(nproc)" && sudo make install)
sudo systemctl enable --now nqptp
[ -d shairport-sync ] || git clone -q https://github.com/mikebrady/shairport-sync.git
(cd shairport-sync && git fetch -q --tags && git checkout -q "$SPS_TAG" && git clean -fdxq && autoreconf -fi \
  && ./configure --prefix=/opt/shairport-ap2 --sysconfdir=/opt/shairport-ap2/etc --with-airplay-2 \
       --with-stdout --with-avahi --with-ssl=openssl --with-soxr --with-metadata --with-pipe \
  && make -j"$(nproc)" && sudo make install)
/opt/shairport-ap2/bin/shairport-sync -V
echo "Restart Open House to pick it up: sudo systemctl restart openhouse"
