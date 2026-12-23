# For the admin

The System and Users pages, and problem reports. Only admins see them.

On a phone the tables of both pages are lists of cards.

## Users {#users}

[Users](/admin) lists the accounts with their budget, risk profile, home house, number of
characters and last login. From there you can create an account, reset a password, enable
or disable an account and make someone an admin. You cannot disable yourself or remove
your own admin rights, and the last admin stays. Disabling an account logs that user out
on every device; the old logins stay ended when you enable the account again.

A password you choose for someone else is temporary: at the next login they must replace
it before they can use anything. Open a name for a read-only view of that user's
settings, characters, today's plan and inventory. Users never see each other's data.

## Problem reports {#problem-reports}

Users send reports from the help section or the "Report a problem" link in the menu (at
most {{feedback_per_hour}} an hour each). The [report list](/admin/feedback) shows the
text, who sent it and from which page; mark a report resolved when it is dealt with. The
admins' Discord channel only hears that a report arrived, never its text.

## System {#system}

[System](/system) shows the health of the data pipeline: the latest snapshot per stream,
disk use and database size, the runs of the background jobs with their failures, the
diagnostics that check the sales inference, item-name coverage and the pipeline version.
Its Performance card lists the slowest API routes since the api last started (middle and
95th-percentile response time of each route's last {{route_times_keep}} calls) and how long each
background job took over the last week; check it when a page feels slow.
The job runs, the diagnostics and the alert history are kept {{log_retention_days}} days. The
newest successful run of each job and the newest result of each diagnostic stay, however
old; the size figures cover every table of the database.

The backtest behind the [Model page](/model) is started by hand:
`docker compose -f deploy/docker-compose.yml run --rm --no-deps worker fah backtest --all`.
It waits whenever the collector works and continues after an interruption. `fah
track-record` shows what the newest runs say about each strategy and tier; `--apply` lets
it count in everyone's recommendations, `--clear` takes that back.

Backups run every day after the maintenance job, into `data/backups/` on the server.

Five wrong passwords within 15 minutes lock a login name. A name that is locked out a
second time within a day stays locked longer each time (lockouts in a row last
{{lockout_steps}}). {{lockout_day_failures}} wrong passwords within a day lock it for a
day, however slowly they come. Admins get an alert each time. To let a locked user in
at once, run `fah users unlock <name>` on the server; nothing needs a restart.
Built-in alerts (a stale collector, a full disk, a failed job, a changed data format,
old hourly history that could not be removed)
reach admins only: in the app, and in a Discord channel of their own that no user's
alerts go to. Without that channel they show in the app only.
