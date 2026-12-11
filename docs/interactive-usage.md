# TIDoS interactive console

[← Docs index](README.md) · [Main README](../README.md) · [Install](install.md) · [Setup &amp; API keys](setup.md) · [CLI usage](cli-usage.md) · [Docker](using-docker.md)

Running `tidos` with **no arguments** opens the interactive, Metasploit-like
console. It is the right choice when you want to explore modules, tune options
by hand, and drive an engagement step by step. For scripted or one-shot runs,
use the [command line](cli-usage.md) instead.

- [Starting the console](#starting-the-console)
- [The prompt](#the-prompt)
- [A typical session](#a-typical-session)
- [Command reference](#command-reference)
  - [Modules](#modules)
  - [Targets](#targets)
  - [Running a module](#running-a-module)
  - [Sessions](#sessions)
  - [Environment and utilities](#environment-and-utilities)
- [Attack aliases](#attack-aliases)

## Starting the console

```bash
# from a local checkout
sudo -E .venv/bin/python3 tidos.py

# or, if installed (pip install -e . / global install)
sudo -E tidos
```

The console **requires root** — several modules open raw sockets (port scans,
ARP, ping/traceroute). `sudo -E` preserves your environment so any
`TIDOS_*_API_KEY` variables (see [setup](setup.md#api-keys)) stay available.
Type `help` at any time for the command list, or `help <command>` for details.

## The prompt

With no module loaded the prompt is:

```
 tidos >
```

Once a module is loaded it shows the module name:

```
 tidos(subdom) >
```

`leave` drops the module and returns you to the bare `tidos >` prompt.

## A typical session

```
 tidos > vicadd https://target.example     # add a target
 tidos > list osint-passive                # browse a category
 tidos > load subdom                        # load a module by name
 tidos(subdom) > opts                       # see its options
 tidos(subdom) > set BRUTE n                # tune an option
 tidos(subdom) > attack                     # run it against the target(s)
 tidos(subdom) > leave                      # unload, back to tidos >
 tidos > sessions save recon1              # cache the session
 tidos > q                                  # quit
```

Options you do not set are prompted for interactively when the module runs; in
the non-interactive [CLI](cli-usage.md) the module default is used instead.

## Command reference

### Modules

| Command | What it does |
| --- | --- |
| `list [category]` | List modules in a category. With no category, lists the categories: `all`, `aid`, `infdisc`, `osint-active`, `osint-passive`, `post`, `scan`, `sploit`, `vlnysis`. |
| `find <term>` | Search modules whose name or description contains `<term>`. |
| `load <module>` | Load a module. Accepts the short name (`load subdom`) or the full dotted path. |
| `info` | Show the loaded module's description and options. |
| `opts` | Show just the loaded module's options. |
| `set <OPT> <VAL>` | Set an option on the loaded module (exactly one space; use `none` for an empty value). |
| `leave` | Unload the current module. |

### Targets

| Command | What it does |
| --- | --- |
| `vicadd <target>` | Add a target. `--ip` marks it as an IP rather than a URL; `--net <range>/<mask>` adds every host in a local network range. |
| `vicdel <target>` | Remove a target from the list. |
| `viclist` | List the current targets. |

### Running a module

| Command | What it does |
| --- | --- |
| `attack` | Run the loaded module against the target(s). Configured options are applied; unset options are prompted for. **Aliases: `run`, `execute`, `fire`.** |
| `processes <n>` | Set the number of worker processes for parallelised modules (default 5). |
| `tor on` / `tor off` | Pipe module HTTP traffic (and its DNS) through Tor. Needs a SOCKS proxy on `127.0.0.1:9050`; verified against check.torproject.org before any attack. Raw sockets (port scans, ping/traceroute, TLS cert grabs) do **not** go through Tor. |

### Sessions

`sessions` caches and restores your work:

| Command | What it does |
| --- | --- |
| `sessions list` | List saved sessions. |
| `sessions save <id>` | Save the current session as `<id>`. |
| `sessions load <id>` | Restore session `<id>`. |

Add the `--val` flag (or a `.val` id) to save configured module options too.
Quitting with `q` does **not** auto-save — use `sessions save` first.

### Environment and utilities

| Command | What it does |
| --- | --- |
| `netinfo` | Show local/public network information (public IP shows the Tor exit when Tor is on). |
| `creds` | Manage stored target credentials. |
| `fetch` | Check for and install framework updates (tracks GitHub release tags). |
| `phpsploit` | Launch the external phpsploit framework (must be downloaded separately). |
| `colour` / `color` | Toggle coloured output (`colours`, `colors` also work). |
| `clear` | Clear the terminal. |
| `intro` | Reprint the intro banner. |
| `help [command]` | Show the command list, or help for one command. |
| `q` / `quit` / `exit` | Terminate the session and quit. |

## Attack aliases

`attack` is the command you will use most, so it answers to several verbs — all
of these are equivalent:

```
 tidos(sqli) > attack
 tidos(sqli) > run
 tidos(sqli) > execute
 tidos(sqli) > fire
```
