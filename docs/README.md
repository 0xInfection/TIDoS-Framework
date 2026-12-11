# TIDoS documentation

[← Main README](../README.md)

| Guide | Covers |
|---|---|
| [install.md](install.md) | System packages, local / global / Docker installs, optional tools, first launch, [updating](install.md#5-updating) |
| [setup.md](setup.md) | API keys and environment variables, third-party services each module contacts, Tor, module options, automation, output locations |
| [using-docker.md](using-docker.md) | Building and running TIDoS in Docker: the console, CLI one-shots, API keys, keeping output, Tor |
| [cli-usage.md](cli-usage.md) | The path-addressed command line (`tidos -u <url> -m <phase>/<sub>/<module>`), one-shot scans and flags |
| [interactive-usage.md](interactive-usage.md) | The interactive console: the prompt, loading modules, setting options, targets, sessions, Tor, and the full command reference |

Quick start:

```bash
git clone https://github.com/0xinfection/tidos-framework.git && cd tidos-framework
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export TIDOS_SHODAN_API_KEY=...          # only the keys you need; see setup.md
sudo -E .venv/bin/python3 tidos.py
```
