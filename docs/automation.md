# Automation

todoist-scheduler does one pass and exits. To keep your day planned, run it on a schedule. A setup that works well:

| When | Command | Why |
|---|---|---|
| Once each morning | `todoist-overdue` | Brings yesterday's unfinished tasks to today and schedules everything |
| Every 30 minutes during the day | `todoist-scheduler` | Places new tasks, and re-places its own tasks that a meeting landed on or that you did not get to |

Both commands are safe to run repeatedly: a task that already has a time is left alone unless the scheduler placed it and it now conflicts or was missed.

Whatever runs the commands needs three things: `TODOIST_API_TOKEN` in its environment, the `gog` calendar CLI on its `PATH` and signed in, and your config file.

## Keeping the token out of your crontab

Put the token in a file only you can read:

```bash
mkdir -p ~/.config/todoist-scheduler && umask 077 && echo 'TODOIST_API_TOKEN=your-token' > ~/.config/todoist-scheduler/env
```

The examples below load it from there.

## cron

Scheduled jobs run with a minimal `PATH`, so use full paths. Find them with `command -v todoist-scheduler` and `command -v gog`, and put both directories in `PATH`.

```cron
PATH=/home/you/.local/bin:/usr/local/bin:/usr/bin:/bin
LOG=/home/you/.local/state/todoist-scheduler.log

0 7 * * *       set -a; . $HOME/.config/todoist-scheduler/env; todoist-overdue >> $LOG 2>&1
*/30 8-20 * * * set -a; . $HOME/.config/todoist-scheduler/env; todoist-scheduler >> $LOG 2>&1
```

Create the log directory first (`mkdir -p ~/.local/state`). cron uses the system timezone; the scheduler itself uses the `timezone` in your config.

## systemd (Linux)

`~/.config/systemd/user/todoist-scheduler.service`:

```ini
[Unit]
Description=Schedule Todoist tasks into free calendar time

[Service]
Type=oneshot
EnvironmentFile=%h/.config/todoist-scheduler/env
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=%h/.local/bin/todoist-scheduler
```

`~/.config/systemd/user/todoist-scheduler.timer`:

```ini
[Unit]
Description=Run todoist-scheduler every 30 minutes during the day

[Timer]
OnCalendar=*-*-* 08..20:00/30
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
systemctl --user enable --now todoist-scheduler.timer
```

See runs with `journalctl --user -u todoist-scheduler`. For the morning rollover, copy both files with `todoist-overdue` as the command and `OnCalendar=*-*-* 07:00`. To keep timers running while you are logged out: `loginctl enable-linger $USER`.

## launchd (macOS)

`~/Library/LaunchAgents/com.example.todoist-scheduler.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.example.todoist-scheduler</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>-c</string>
    <string>set -a; . "$HOME/.config/todoist-scheduler/env"; exec todoist-scheduler</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/Users/you/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
  <key>StartInterval</key><integer>1800</integer>
  <key>StandardOutPath</key><string>/tmp/todoist-scheduler.log</string>
  <key>StandardErrorPath</key><string>/tmp/todoist-scheduler.log</string>
</dict>
</plist>
```

```bash
launchctl load ~/Library/LaunchAgents/com.example.todoist-scheduler.plist
```

`StartInterval` runs it every 30 minutes around the clock; the scheduler only places tasks inside your configured hours.

## Running it from an AI agent

Any agent that can run shell commands can drive todoist-scheduler. It is a good fit: the agent runs one command, gets one JSON report, and tells you what could not be scheduled.

The agent should run:

```bash
todoist-scheduler --json
```

and read the report described in [usage.md](usage.md#json-output). `ok: false` or a non-zero exit means something failed; `unscheduled` lists the tasks that did not get a slot, each with a `reason`.

An agent can also do the classifying itself, with no LLM configured in todoist-scheduler: before running the command, it adds labels such as `30m`, `offline` or `noschedule` to tasks in Todoist. Labels always win over the built-in guesses. To have todoist-scheduler call a model instead, see [classifier.md](classifier.md).

### The skill file

[`skills/todoist-scheduler/SKILL.md`](../skills/todoist-scheduler/SKILL.md) tells an agent when and how to use the tool. It follows the [Agent Skills](https://agentskills.io/specification) format, which several agent harnesses read. Where to put it:

| Harness | Location |
|---|---|
| OpenClaw | `openclaw skills install ./skills/todoist-scheduler`, or copy the folder to `~/.openclaw/skills/` |
| Hermes Agent | copy the folder to `~/.hermes/skills/productivity/todoist-scheduler/` |
| Claude Code | copy the folder to `~/.claude/skills/` or a project's `.claude/skills/` |
| NanoClaw | copy the folder to `container/skills/` in your NanoClaw checkout |

These locations come from each harness's own documentation. The agent's environment needs the same three things as any other runner: the token, `gog`, and the config. For an agent that runs in a container, that means inside the container.

### Scheduling inside the agent

Most harnesses have their own scheduler, which you can use instead of cron. The commands below are from each tool's documentation and have not been run against this project; check the linked docs for your version.

OpenClaw ([docs](https://docs.openclaw.ai/automation/cron-jobs)):

```bash
openclaw automations create "0 7 * * *" "Run todoist-overdue and tell me which tasks could not be scheduled." --name "Plan my day"
```

Hermes Agent ([docs](https://hermes-agent.nousresearch.com/docs/user-guide/features/cron)):

```bash
hermes cron create "0 7 * * *" "Run todoist-overdue and tell me which tasks could not be scheduled." --skill todoist-scheduler
```

NanoClaw ([docs](https://github.com/nanocoai/nanoclaw/blob/main/docs/scheduled-tasks.md)):

```bash
ncl tasks create --group <agent-group-id> --name "plan my day" --recurrence "0 7 * * *" --prompt "Run todoist-overdue and tell me which tasks could not be scheduled."
```
