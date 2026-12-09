#!/usr/bin/env bash
set -euo pipefail

application_dir="${APPLICATION_DIR:-/home/ec2-user/Muni-La-Serena}"
legacy_media="${application_dir}/media"
persistent_media="/var/lib/muni-la-serena"
service_user="ec2-user"
service_group="ec2-user"

sudo install -d -o "$service_user" -g "$service_group" -m 0750 "$persistent_media"

if [ -d "$legacy_media" ]; then
    sudo cp -a "$legacy_media/." "$persistent_media/"
fi

sudo chown -R "$service_user:$service_group" "$persistent_media"
sudo chmod -R u+rwX,g+rX,o-rwx "$persistent_media"