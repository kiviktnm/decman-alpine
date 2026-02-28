# decman-alpine

[decman](https://github.com/kiviktnm/decman) plugins for Alpine Linux: package management via `apk` and service management via OpenRC.

## Plugins

### apk

Manages all explicitly installed packages (Alpine's "world" file at `/etc/apk/world`). Packages not declared by decman are removed. Dependencies are handled automatically by apk.

- `apk upgrade` is run before installing/removing packages
- `apk add` / `apk del` for install/remove

### openrc

Manages OpenRC services in the `default` runlevel via `rc-update add/del`. Uses store-based diffing to determine which services to enable or disable.

## Installation

decman and this plugin are not available from PyPI. Install from Git.

### On Alpine

```bash
apk add python3 py3-pip git

python3 -m venv /opt/decman
/opt/decman/bin/pip install git+https://github.com/kiviktnm/decman.git
/opt/decman/bin/pip install git+https://github.com/kiviktnm/decman-alpine.git
ln -sf /opt/decman/bin/decman /usr/local/bin/decman
```

### Via cloud-init (LXC first boot)

When deploying Alpine LXC containers via Incus with cloud-init:

```yaml
#cloud-config
packages:
  - python3
  - py3-pip
  - git

runcmd:
  - python3 -m venv /opt/decman
  - /opt/decman/bin/pip install git+https://github.com/kiviktnm/decman.git
  - /opt/decman/bin/pip install git+https://github.com/kiviktnm/decman-alpine.git
  - ln -sf /opt/decman/bin/decman /usr/local/bin/decman
```

### Updating

```bash
/opt/decman/bin/pip install --upgrade \
  git+https://github.com/kiviktnm/decman.git \
  git+https://github.com/kiviktnm/decman-alpine.git
```

## Usage

```python
import decman
from decman.plugins.apk import packages as apk_packages
from decman.plugins.openrc import services as openrc_services

class HttpProxy(decman.Module):
    def __init__(self):
        super().__init__("http-proxy")

    @apk_packages
    def pkgs(self) -> set[str]:
        return {"nginx", "certbot"}

    @openrc_services
    def svcs(self) -> set[str]:
        return {"nginx"}
```

The `@apk_packages` decorator declares packages to install. The `@openrc_services` decorator declares services to enable in the `default` runlevel.
