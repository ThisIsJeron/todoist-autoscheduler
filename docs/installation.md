# Installation

Setup has four one-time parts: a Todoist token, Todoist's calendar integration, a Google Calendar command-line tool, and todoist-autoscheduler itself. Allow about 20 minutes; most of it is the Google sign-in in step 3.

Requirements: Python 3.11 or newer, a Todoist account on a plan that includes the calendar integration, and a Google account.

## 1. Get a Todoist API token

In Todoist: click your avatar, then **Settings > Integrations > Developer > Copy API token**.

Put it in the environment of whatever runs the scheduler:

```bash
export TODOIST_API_TOKEN=your-token
```

The token gives full access to your Todoist. Do not commit it or put it in the config file. [automation.md](automation.md#keeping-the-token-out-of-your-crontab) shows how to store it for scheduled runs.

## 2. Turn on Todoist's Google Calendar integration

todoist-autoscheduler does not write to your calendar to place tasks. It sets a time on the task in Todoist, and Todoist's own integration mirrors the task to Google Calendar.

In Todoist: **Settings > Calendars > Connect Google Calendar**, choose your account, and grant all the permissions it asks for. Then turn on **Sync tasks to calendar**. Todoist creates a Google calendar named **Todoist**.

Two things to know about that calendar:

- Do not delete it. That stops the integration.
- Turning **Sync tasks to calendar** off deletes every event in it.

You need that calendar's ID for the config. Either:

- in Google Calendar, open **Settings**, pick the **Todoist** calendar on the left, and copy **Calendar ID** from the **Integrate calendar** section; or
- after step 3, run `gog calendar calendars --account you@example.com` and copy the ID of the calendar named Todoist.

It looks like `abc123...@group.calendar.google.com`.

## 3. Install and sign in to the calendar CLI

todoist-autoscheduler reads your calendar through [gogcli](https://github.com/openclaw/gogcli), a standalone Google command-line tool whose binary is called `gog`. It does not need OpenClaw, despite the repository's home. To use a different tool, see [calendar.md](calendar.md). Follow [its install guide](https://github.com/openclaw/gogcli/blob/main/docs/install.md); the short version:

```bash
brew install openclaw/tap/gogcli
```

or, with Go installed:

```bash
go install github.com/openclaw/gogcli/cmd/gog@latest
```

Signing in needs a Google OAuth client of your own. Create a **Desktop** OAuth client in a Google Cloud project with the Calendar API enabled, download its JSON file, then:

```bash
gog auth credentials set ~/Downloads/client_secret_*.json
```

```bash
gog auth add you@example.com --services calendar
```

```bash
gog auth doctor --check
```

Check that it can see your calendars:

```bash
gog calendar calendars --account you@example.com
```

If your binary has a different name or is not on `PATH`, set `calendar_cli` in the config.

The scheduler only reads the calendar, unless you set `completed_tasks.action` to `all_day` or `delete`, in which case it also updates or deletes events on the Todoist calendar.

## 4. Install todoist-autoscheduler

Pick one.

**uv** (recommended; installs the two commands in their own environment):

```bash
uv tool install git+https://github.com/ThisIsJeron/todoist-autoscheduler
```

**pipx:**

```bash
pipx install git+https://github.com/ThisIsJeron/todoist-autoscheduler
```

**pip, into an environment you manage:**

```bash
pip install git+https://github.com/ThisIsJeron/todoist-autoscheduler
```

**From a clone** (for development, or to pin a commit):

```bash
git clone https://github.com/ThisIsJeron/todoist-autoscheduler
```

```bash
pip install -e ./todoist-autoscheduler
```

**Without installing.** The tool has no dependencies, so a clone and Python are enough:

```bash
PYTHONPATH=todoist-autoscheduler/src python3 -m todoist_autoscheduler --dry-run
```

```bash
PYTHONPATH=todoist-autoscheduler/src python3 -m todoist_autoscheduler.overdue --dry-run
```

To upgrade: `uv tool upgrade todoist-autoscheduler`, `pipx upgrade todoist-autoscheduler`, or `git pull` in a clone.

## 5. Create your config

```bash
mkdir -p ~/.config/todoist-autoscheduler
```

```bash
curl -fsSL https://raw.githubusercontent.com/ThisIsJeron/todoist-autoscheduler/main/config/example.toml -o ~/.config/todoist-autoscheduler/config.toml
```

(From a clone: `cp config/example.toml ~/.config/todoist-autoscheduler/config.toml`.)

Edit the three required values:

```toml
account = "you@example.com"                          # the account from step 3
timezone = "Europe/Berlin"                           # your IANA timezone
todoist_calendar = "abc123@group.calendar.google.com"  # the ID from step 2
```

Everything else has a default. Work hours, lunch and the scheduling window are the ones most people change; see [configuration.md](configuration.md).

## 6. First run

```bash
todoist-autoscheduler --dry-run
```

This reads your tasks and calendar and prints what it would schedule, without writing anything. If the plan looks right:

```bash
todoist-autoscheduler
```

Open Todoist: the tasks now have times, durations and an `autoscheduled` label, and once Todoist has synced they appear on the Todoist calendar in Google Calendar.

Next: [run it on a schedule](automation.md).

If something goes wrong, see [troubleshooting.md](troubleshooting.md).
