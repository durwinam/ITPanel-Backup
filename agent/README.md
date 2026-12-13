# Remote Node collection protocol

Current release uses OpenSSH with pinned host keys and captures `/opt/$NODE_NAME`, `/etc/$NODE_NAME`, `/var/lib/$NODE_NAME`, and `/etc/systemd/system/$NODE_NAME.service`. A signed, least-privilege resident agent is a planned follow-up; this directory intentionally does not ship an unreviewed privileged daemon.
