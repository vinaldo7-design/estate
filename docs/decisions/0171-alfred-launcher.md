# 0171: Alfred.app, so Full Disk Access goes to Alfred and not to Python

Date: 2026-12-11. Written by Claude Code, not Fox. Mr Nair asked for the safer route to reading iMessage and WhatsApp.

## Frame

Reading `chat.db` and WhatsApp's store needs Full Disk Access. macOS gives it to a program and to whatever that program starts. The supervisor is started as Python itself, so the access would go to that copy of Python, and every Python program on the Mac that uses it would be able to read the whole disk.

## Chosen

- **A small program, `Alfred.app`, that launchd starts in Python's place.** It starts the command it is given, passes on launchd's signals, waits, and exits as the command did (`scripts/launcher/alfred_launcher.c`, about 50 lines of C). It reads no file, opens no socket and takes no setting.
- **Full Disk Access is granted to `Alfred.app`.** It then reaches what Alfred runs and nothing else on the Mac.
- **Nothing installs it.** `scripts/build_launcher.sh` builds it into the home's `app/` folder (`~/.alfred/app/` while the data keeps its old name). `scripts/install_supervisor.sh --launcher --yes` installs the supervisor's agent started through it. Without `--launcher` the installer does what it did before. Granting the access in System Settings is his step.

## Why

One line in the access list that says Alfred, in place of one that says Python. If it is ever switched off, only Alfred loses it.

## Second choice

A separate reader with the access that copies the two message stores into `~/.alfred` for Alfred to read. Fox's builds would then be outside the access. It lost because the copies would be readable by every program he runs, which is wider than what it replaces.

## Not done

- **Fox's builds still inherit the access.** They run inside Alfred's own process, so they are among what Alfred starts. Keeping them out needs the build subprocess started with the access disclaimed, which the Claude Agent SDK does not offer. Fox's hook already refuses reads outside his worktree.
- **Not proven on this Mac.** The program is built and tested: commands, exit codes and signals pass through. That macOS attributes the supervisor's reads to `Alfred.app` once it is granted is how launchd agents are documented to behave; it has not been tried here, because that needs the grant and a restart.
- The build is signed for this Mac only, with no certificate. Building it again means switching the access off and on again.
