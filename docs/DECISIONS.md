# Decisions

Format: context → decision → consequences. Newest last.

### D-001 Modular monolith with src-layout package `undm` (2026-11-17)
Single deployable backend with strict internal layers is simplest to run on an
engineer's workstation and keeps boundaries testable. `src/` layout avoids import
mistakes. Later extraction (workers, site provisioning agent) goes along existing
package boundaries.

### D-002 PostgreSQL primary; SQLite for tests and development fallback (2026-11-17)
PostgreSQL is the supported store (directive 7). The ORM models avoid
PostgreSQL-only types so in-memory SQLite gives fast tests and a no-admin fallback on
workstations. A dedicated test suite (`test_postgres.py`) runs the migrations and the
full flow on PostgreSQL and checks that migrations match the models. SQLite is not
supported for shared use.

### D-003 Deployment state names follow directive 15, plus RECOVERING (2026-11-17)
States: DRAFT, VALIDATING, AWAITING_APPROVAL, READY, PREFLIGHT, BACKING_UP, DEPLOYING,
VERIFYING, RECOVERING, SUCCEEDED, FAILED, ROLLED_BACK, RECOVERY_REQUIRED, CANCELLED.
RECOVERING is added so that a crash during rollback is distinguishable. FAILED is used
only when no device was changed.

### D-004 Execution runs in-request for now; job runner decision deferred (2026-11-17)
Simulated deployments finish in milliseconds. Every lifecycle step is committed as it
happens and interrupted runs are resolved at startup, so a crash cannot leave a
deployment looking untouched. Before real devices (Phase 5) a persistent runner is
required. Evaluation criteria: no extra infrastructure on a workstation, retries only
for idempotent steps, visibility, cancellation. Leading candidate: a PostgreSQL-backed
queue (e.g. a jobs table with `SELECT … FOR UPDATE SKIP LOCKED`, or the Procrastinate
library), which avoids adding Redis/RabbitMQ. Celery/RQ/Dramatiq rejected for now
because they add a broker.

### D-005 Frontend: Mantine + TanStack Query + React Router (2026-11-17)
Mantine provides accessible inputs, tables, modals, steppers and theming without a CSS
framework build step. TanStack Query handles server state and invalidation. Topology
library (likely React Flow) to be chosen in Phase 3; not installed yet.

### D-006 Built-in templates are package code with a verification status (2026-11-17)
Templates are versioned with the code and covered by golden tests. Each declares the
intent features it supports and a `verification` status
(`docs_reviewed_not_lab_verified` for all current ones). User template libraries will
live in the database (Phase 2).

### D-007 Verification is textual for now (2026-11-17)
Merge mode: every intended line must be present in the read-back running config.
Replace mode: normalized running config must equal the intended config. This is
adequate for the simulation; real platforms will need platform-aware parsing (config
normalization, defaults, ordering) and structured verification (e.g. via APIs).

### D-008 Actor header is attribution, not authentication (2026-11-17)
`X-UNDM-Actor` records who acted in the audit trail during Phase 1. The backend must
only listen on localhost until authentication (milestone M1) exists.

### D-009 No global "enable impacting actions" switch (2026-11-17)
TNDM shows such a checkbox (SC-03). UNDM classifies every operation as read-only or
impacting; read-only operations run directly, impacting ones only via a deployment plan
with preview, approval, backup and verification. This is stricter and auditable.

### D-010 Device locks are a column claimed atomically (2026-11-17)
`devices.locked_by_deployment_id` is set with one conditional UPDATE for all targets;
if fewer rows than targets are claimed the transaction is rolled back. Works on
PostgreSQL and SQLite; survives process restarts (released by startup recovery).

### D-011 Device environment attribute with policy (2026-11-17)
Every device is `simulated`, `lab` or `production`. Simulated drivers may only be used
with simulated devices and vice versa, so a simulation can never be mistaken for
equipment. Deployments to production devices are disabled by default
(`UNDM_ALLOW_PRODUCTION_DEPLOYMENTS=false`).

### D-012 Preflight checks device identity (2026-11-17)
If an inventory record has an observed serial number, preflight refuses a device that
reports a different one (protects against wrong IP / replaced hardware).

### D-013 Credentials live in the OS credential store (2026-11-18)
`keyring` gives Windows Credential Manager / macOS Keychain / Secret Service without extra
infrastructure, matching the "runs on an engineer's workstation" goal. The database keeps
only a reference. Secrets are write-only through the API. When no OS store exists (e.g. a
headless Linux container) the API says so and the `env` provider remains available.

### D-014 First real drivers: SSH CLI via Netmiko, marked experimental (2026-11-18)
Netmiko 4.8 provides `aruba_aoscx`, `fortinet` and `cisco_xe` device types, so one generic
SSH driver plus small platform classes cover all three initial families. Session behaviour
was checked in Netmiko's source: AOS-CX `no page` and IOS-XE `terminal length 0` are
session-only; FortiOS may temporarily change `config system console / set output` and
restores it on disconnect (documented to the user). Netmiko does not implement saving for
FortiOS; the driver reports reliance on FortiOS' default automatic save instead of claiming
a save. Capabilities declared: SSH, backup, merge apply. Not declared: replace, rollback,
firmware — the orchestrator therefore ends failures in manual recovery. Fact parsers are
best-effort and tested only with synthetic output until lab validation.

### D-015 Real-device safety switches (2026-11-18)
See `undm.services.policy` and SECURITY_BOUNDARIES. Read-only access to lab devices is on;
writes, production read-only and production deployments each need an explicit setting,
re-checked at execution time. The header shows whether real-device changes are enabled.

### D-016 Platform-aware verification hooks (2026-11-18)
Real devices print configuration with their own indentation and hide defaults (`no shutdown`).
Drivers expose `expected_lines()` / `present_lines()`; the orchestrator compares those.
Simulated drivers keep exact (indentation-sensitive) comparison.

### D-017 Imported configurations are deployed as-is (2026-11-18)
User-supplied files are normalised (BOM, CRLF) and stored as immutable `imported`
versions with `verification=user_supplied_not_validated`; they are not checked against
intent. The UI labels them and recommends comparing with the latest backup first.

### D-018 Firmware workflow (2026-11-18)
Images must have a vendor SHA-256 that matches before approval; approved, non-retired
images only; offline compatibility by platform + model list + minimum-version rule;
downgrades refused. Plans require a maintenance window (≤ 24 h) and an approver who is not
the creator, regardless of the general separate-approver setting. Devices are upgraded one
at a time, stopping at the first failure. Real drivers declare no firmware capability:
per-model procedures need vendor documentation and lab validation first. Vendor signature
verification is not implemented.

### D-019 Topology: graph is the truth, positions are layout (2026-11-18)
Links connect named interfaces of two devices and carry mode (routed/access/trunk) and
VLANs. Positions are stored separately and not audited. Validation: interface used twice,
self links, subnet mismatch on routed links, access-link VLAN count, VLANs missing from
device intent, duplicate IPs across the project, isolated devices. React Flow 13 (MIT).

### D-020 Alembic batch mode (2026-11-18)
Migrations run in batch mode so they work on SQLite (the documented workstation fallback,
which cannot ALTER columns) as well as PostgreSQL. Upgrade/downgrade was tested on a SQLite
database containing data from the previous version.

### D-021 Aruba 2930F is a separate platform: ArubaOS-Switch (2026-11-19)
The 2930F runs ArubaOS-Switch (ProCurve lineage), not AOS-CX: different CLI, config format
(per-VLAN contexts closed with `exit`, quoted names, masks written out) and firmware naming
(`WC.16.x`). Added platform `aos_switch` with its own template, simulated driver and
experimental SSH driver (Netmiko `aruba_osswitch`, behaviour checked in Netmiko's source).
The device edit form warns when a driver's OS does not match the device's OS.

### D-022 Sanitized diagnostics for sharing real output (2026-11-19)
Real outputs are needed to validate drivers, but may identify sites and equipment. The
diagnostics export masks IPs, MACs (incl. HP format), serials, names/contacts/locations and
secrets with stable placeholders, from data UNDM already stored (no device contact).
Pattern-based, so the user reviews it before sharing.

### D-023 Real output becomes fixtures with fictional identifiers (2026-11-19)
Sanitized real output is stored under `backend/tests/fixtures/<model>_<firmware>/` with the
exact layout and whitespace kept, and masked identifiers replaced by fictional values, so
parsers are tested against what devices really print. Drivers state the model/firmware
combinations their parser was checked on (`parser_validated_on`), shown in the facts.

### D-024 Merge previews show intended lines, not a full diff (2026-11-19)
Found while preparing the first real dry run: a full unified diff of the running config
against a few intended lines showed nearly the whole real configuration as "removed",
although merge mode removes nothing. Merge previews now list each intended line as "+"
(will be added) or unchanged (already present), using the driver's verification hooks.
Replace mode keeps the full diff. The intent editor defaults the hostname to the observed
hostname and warns before a rename.

### D-025 Console bootstrap is a provisioning workflow outside the deployment lifecycle (2026-11-19)
A factory-default device cannot be previewed against or approved over the network, and
the technician is alone at the bench. Console bootstrap therefore has its own safeguards
instead of the Draft→Approve lifecycle: exact command preview, typed device-name
confirmation, the real-device write switch, a factory-default check (refuses switches
with site configuration or a password unless explicitly overridden), stop at the first
error, save only after read-back matches, idempotent re-runs, audit record, transcript.
The backend opens the PC's COM port itself (pyserial), so no separate agent is needed
while UNDM runs on the technician's PC.

### D-026 Per-device bootstrap settings; temporary staging address (2026-11-19)
Bootstrap settings (VLAN, name, untagged port, address) are stored on each device, not
hard-coded, so the two switch roles keep their own port. The product owner approved
giving one switch 192.168.1.2 during staging so both can be on the bench at once.

### D-027 Secrets mentioned in conversation are never recorded (2026-11-19)
A password was shared in the development conversation. It is not written to code, docs,
fixtures, tests or commits. Operators enter passwords only in UNDM's credential store.
Empty passwords are allowed there because factory-default devices have none.

### D-028 Follow the team's FortiGate upgrade practice (2026-11-19)
The team upgrades FortiGate 101F from 7.2.7 directly to 7.6.5. UNDM will perform that
single step and not invent intermediate versions; the firmware image's
"minimum version to upgrade from" rule stays available if the team wants to enforce a path.

### D-029 TFTP first, served by UNDM itself (2026-11-18)
The product owner chose TFTP as the first file-transfer method ("if we test and it fails,
then we look at another method"). UNDM carries its own TFTP server instead of depending on
a separate tool: read-only, serves only files published for the running job, each file
only to the one device address it is meant for, started when a real-device job needs it
and stopped when the job ends. It is tested against an independent client (tftpy).

### D-030 Firmware on real devices has its own switch (2026-11-18)
`UNDM_ENABLE_REAL_DEVICE_FIRMWARE` is required in addition to the write switch; dry runs
stay allowed. The second-approver rule for firmware stays on by default and can be turned
off explicitly (`UNDM_FIRMWARE_REQUIRE_SEPARATE_APPROVER=false`) for one technician staging
new units on an isolated bench. The maintenance window stays mandatory.

### D-031 Interactive device dialogues: answer only what is known, prove success (2026-11-18)
Commands that ask questions are run by a dialogue routine with an explicit list of
(question, answer) pairs. An unrecognised question is never answered: the step ends and
the device's text is shown in the job events. A step is reported successful only on
independent evidence: for the 2930F image copy, UNDM's own TFTP record must show the whole
file was fetched by that switch **and** `show flash` must show the expected version; a
restart counts as started only after the confirmation was actually sent.

### D-032 A supplied file is applied the way its kind requires (2026-11-18)
Drivers can describe a supplied configuration file offline (`inspect_config_file`): a full
backup is restored as a whole (replace), a CLI script is a list of changes (merge).
Deployment creation refuses a mismatch, a file with structural problems, and a kind the
driver cannot apply yet. Reason: sending a 12,000-line FortiGate backup line by line, or
"restoring" a script, would leave a device in an undefined state. The report counts
secrets but never contains them.

### D-033 FortiGate staging follows the team's two-file method (2026-11-18)
Base file (full backup, common to all sites) first, then the site script, with a named
revision saved after each — as the team does by hand. The site script will be run one
statement at a time and stop at the first unexpected reply, which is stricter than pasting
(pasting continues after errors). Details and open questions:
`docs/vendor-support/fortigate-101f-staging.md`.

_Note: entries above dated 2026-11-19 were written on 2026-11-18._

### D-034 FortiGate order and credentials (2026-11-19)
Answers from the product owner: the base file is restored **after** the firmware upgrade
(7.2.7 → 7.6.5, then base); the base file is edited by the team to carry the approved admin
password, so one stored credential is valid throughout; when the site file is pasted, the
only error is the one for the first `end`; afterwards the CEN tunnel's pre-shared key is set
to an approved value. UNDM follows this order with three approved jobs (firmware, base
restore, site script) and saves a revision named after each file. The first login (forced
password change) stays a manual browser step for now: automating it would need a second
exception to the deployment lifecycle (CLAUDE.md allows only console bootstrap), which needs
the product owner's agreement.

### D-035 How a FortiGate CLI script is run (2026-11-19)
One statement at a time over SSH, reading the reply to each. A reply that looks like an
error stops the run at that line (lines before it stay applied; the rest are not sent); a
bare `end` before the first block may fail without stopping; any other message is recorded
as a warning and the run continues; a question stops the run (never answered). This is
stricter than pasting, which carries on after errors. Verification: every statement
accepted, the hostname the file sets is in place, and a read-back count (FortiOS hides
default values, so a line-by-line comparison would be wrong).

### D-036 Secret values in supplied files come from the credential store (2026-11-19)
A file's clear-text secret settings (for example a tunnel `psksecret` placeholder) are
listed as slots. A plan may map each slot to a credential reference; only the reference is
stored. The value is read at execution and inserted into the copy sent to the device; it is
masked in every message and never stored, logged or returned. Values containing `"`, `\`
or `?` (CLI help) are refused for now. The simulated FortiGate checks the mapping the same
way but only ever holds `ENC <simulated>`.

### D-037 Generic driver hooks instead of vendor branches (2026-11-19)
New, vendor-neutral contract points: `needs_file_server(kind, mode)` (TFTP session for any
job that needs it), an apply result flagged `restarting` (the orchestrator waits for the
device), `verify_configuration` (driver-specific verification, e.g. facts after a full
restore), `create_checkpoint` with capability `supports_configuration_checkpoint` (named
restore point after verification; a failure is a warning), and `prepare_for_device` (secret
insertion). The manual-recovery message now keeps the cause of the failure.

### D-038 The backend checks its database at startup (2026-11-19)
After an update the database may be behind the code (seen on 2026-11-19: a missing column
showed only as "Request failed (500)"). The backend now compares the database revision with
its migrations at startup, reports it in `/api/health`, the UI shows a banner with the exact
command, and database errors say so instead of a generic 500.

### D-039 Black Box files: recognised and simulated first (2026-11-19)
The product owner supplied a Black Box configuration file (loaded today as a file in the
web interface). It is a complete configuration in the switch's CLI syntax, so it is applied
as a whole (replace) — never line by line. UNDM recognises it at import and reports where
the switch answers after loading, its access restrictions, and that the admin password's
"encrypted" value in the sample is only base64 (readable by anyone with the file). The
LIG1014A is in the catalog with a simulated driver only. A real procedure waits for the
answers to Q-26…Q-28: the CLI `copy` syntax with a TFTP URL is not confirmed, and the web
upload is undocumented, so neither is built on guesswork.

### D-040 LE2700A files: XML, recognised and simulated (2026-11-19)
The product owner confirmed the CLI-syntax file is for the LIG1014A and supplied the LE2700A
format: an XML export of the whole configuration. UNDM recognises it at import (complete
file → replace; the single management address after loading and the ports that carry it;
access settings; no accounts in the file; SNMP exposure) and adds the LE2700A to the catalog
with the simulated driver. XML is parsed with the standard library after refusing any
document type or entity declaration, so no new dependency is needed and entity-based attacks
are excluded. The LIG1014A web upload lets the user pick running and/or startup
configuration; the real loading procedure for either model still waits for the switch's
own command output (Q-28) or the web upload details (Q-27, Q-29).

### D-041 2930F complete files loaded by TFTP into the startup configuration (2026-11-19)
The team's 2930F files are complete configurations written by the switch itself. UNDM loads
one as a whole: `copy tftp startup-config <pc> <file> unix` (syntax from the manual of a
sibling model; unverified on the 2930F), then the switch restarts — by itself, or after
`boot system flash primary`, where a "save current configuration" question is always
answered "n" so the old running configuration never overwrites the new file. A file for
another product number is refused. If the file sets an address in the same subnet as the
one UNDM used (e.g. temporary 192.168.1.2 → 192.168.1.1), UNDM reconnects there and, once
the switch is verified, updates the device's address (audited). Verification: hostname as
in the file, plus a count of the file's lines in the running configuration (missing ones
listed as warnings). New general rule: after **any** restart (firmware, FortiGate restore,
2930F load) the serial number is compared with the one read at preflight; a different unit
answering at the address fails the job instead of being verified by mistake.

### D-042 A loaded file may change the login (2026-11-19)
The team's 2930F file sets the approved manager password, while the switch is reached
before loading with the factory login (manager, no password). A configuration plan may
therefore name, per device, a **login after loading** (a credential reference, stored as a
reference only). After the apply, UNDM logs in with it — after the restart, or by logging
in again for a change without restart, as proof that the new login works — and, once the
device is verified, makes it the device's credential (audited `device.credential_changed`).
Without it, the job stops after the restart with "Authentication failed", which the file
check now points out. Generic, not vendor-specific.

### D-043 New 2930F units: first-login credentials set by the console bootstrap (2026-11-19)
A new 2930F shows "Configure the manager credentials :" and "Username:" on the console and
requires a password and its confirmation before anything else (product owner's screenshot).
The console bootstrap — still the single lifecycle exception of D-025, with its preview,
typed confirmation and write switch — now recognises that exact text and sets the device's
attached login: the username, then the password for exactly two password prompts. With no
login attached, or an empty password, it stops before sending anything. A request for the
username again (password refused) or a third password prompt stops it with the switch's
text. The password is never written to the transcript, the result or the audit, which
records only that first-login credentials were set and with which credential. Afterwards the
device's login is the approved one, so later jobs use it from the start.

### D-044 2930F HTTPS certificate created inside the load job (2026-11-19)
The team's 2930F files make the web interface HTTPS-only and say a certificate must exist
before loading. From the team's commands and screenshots of a running unit, the load job
now starts with: `configure`; `crypto pki identity-profile <profile> subject`, answering
exactly the six questions shown (`Enter Common Name(CN) :` … `Enter Country(C) :`) with the
project's certificate subject; `crypto pki enroll-self-signed certificate-name <name>`
(silent, or "already exists" — both accepted, so re-runs are safe); `web-management ssl`;
`end`; `write memory`. Unknown questions or errors stop the job before the file is sent. The
subject is a project setting (organisation details, kept only in the UNDM database; values
that cannot be typed safely into a CLI are refused). It runs only for files that make the
web interface HTTPS-only. This is a generic driver hook (`prepare_before_apply`); a job,
not a new exception to the deployment lifecycle.

### D-045 New 2930F prompts answered exactly (2026-11-19)
A second screenshot of a new unit showed the full sequence after the HPE banner:
"Configure the manager credentials :", "Username:", "Password:", "Re-enter the new
password:". The console bootstrap now answers exactly that sequence; a different password
question, the right questions in another order, or the username asked again stops it with
nothing answered. A unit whose credentials were already set by hand (with the approved
password) is logged into normally and still passes the factory-default check, which looks
at site configuration, not at the password.

### D-046 Console left half-way through a login: start again (2026-11-19, first bench run)
On the first bench run the console was still at "Re-enter the new password:" from a manual
try; the bootstrap's wake-up Enter answered it with an empty password and the switch ended
the session ("Password cannot be empty. / Operation aborted. / Session Terminated, unable to
login."). Nothing was set. The bootstrap now recognises "Session Terminated, unable to
login." and starts the login again (at most twice), so a console left in any login state is
handled. A serial console does not redraw a pending prompt, so it cannot be seen before a
key is pressed; an empty answer is the least harmful key.

### D-047 Console reader: escape codes across reads, line codes as line breaks (2026-11-19)
Second bench run: a serial read ended between ESC and `[24;18H`, so the code stayed in the
text and "Password:" did not start a line. The console reader now holds back the start of
an escape sequence cut off at the end of a read and joins it with the next read, and turns
"next line" (ESC E) and "insert line" (ESC[nL) into line breaks, mirroring Netmiko's
handling of Aruba/ProCurve consoles; other codes are removed. "Password:" is also matched at
the end of the output, independent of line starts.

### D-048 Approved older firmware: an explicit plan option (2026-11-19)
New 2930F units ship with WC.16.11.0001 while the project's approved release is the older
WC.16.10.0025 (product owner). Downgrades stay refused by default; a firmware plan may set
"install the approved version even on devices that run a newer one". The preview marks each
such device as a DOWNGRADE (warning), the deployment page shows a badge, and the plan's audit
records the setting, so the approver sees it before approving. The procedure itself is the
same as an upgrade; if a switch refuses the older image, the job stops with its answer.

### D-049 Times are UTC everywhere, and shown as UTC (2026-11-19)
The network's time is UTC+0 (product owner). The database returns every timestamp with
its zone (`UtcDateTime`; SQLite stores none, which made the API send zone-less times that
browsers read as local time). The interface shows times as `YYYY-MM-DD HH:MM:SS UTC`,
whatever the PC's time zone, and the maintenance window is entered in UTC. Device logs,
UNDM events and the audit log can be compared directly.

### D-050 Approved release in both image slots: secondary written after the primary is verified (2026-11-23)
Team standard (product owner): the approved release in the primary **and** secondary flash.
A firmware plan may set "also write the approved version into the secondary flash". Drivers
declare it as a capability (`supports_firmware_secondary_image`); the 2930F procedure uses
the same command as for primary with the other slot (`copy tftp flash <pc> <file> secondary`)
and requires `show flash` to report the target there. Order: the secondary is written only
after the device has restarted and runs the target from primary, so a new image that does
not boot never leaves both slots without the previous release. A device already on the
target gets only its secondary written (no restart). A newer secondary is overwritten only
when the plan allows the approved older version (D-048). A failed or unconfirmed secondary
ends in "manual check" with the running version stated; the working primary is not rolled
back. Because the team's files switch the TFTP client off, both slots are written before
the file load. The second transfer of the same file is told apart from the first, so an
earlier fetch never counts as the secondary's.

### D-051 Stop button; runs continue on the server (2026-11-23)
Bench: after a file load the switch answered on another port than the laptop's, so UNDM
kept waiting for it; the browser reported the long request as failed while the run went
on. Now: (1) the page starts a run in the background (`execute?background=true`) and
follows its events; the run no longer depends on one open browser request (the API keeps
the synchronous form for scripts and tests). (2) **Stop** (`POST /deployments/{id}/stop`,
audited) asks the run to stop at its next safe point: between steps and devices, while
waiting for a device to come back, or while waiting for a device's answer in an SSH
dialogue. A command the device is already carrying out is not undone and no rollback is
started after a stop. Outcome: FAILED "no device was changed" if no device was touched,
otherwise RECOVERY_REQUIRED with the touched devices named for a manual check; devices
not yet reached are SKIPPED. A plan shown as running without a run in this process (e.g.
after a restart) is resolved at once, like the startup recovery. (3) While waiting after a
restart, an event names the address, and a 2930F file load says where the switch answers
after the restart, with VLAN and port ("untagged on port 3"), so the PC can be moved there.

### D-052 2930F load: evidence before restarting; never save over the fetched file (2026-11-23)
Bench: the switch fetched the whole file and restarted, but came back with its previous
configuration (cause open, Q-36). UNDM gaps found and closed: (1) if the switch returns to
its prompt after the load, UNDM restarted it without checking that the file had reached
the startup configuration; it now requires the file's `hostname` in `show config` (the
startup configuration, per the vendor's CLI documentation; not yet seen on the bench)
and otherwise stops without restarting, showing the switch's output. (2) The load dialogue
answered "y" to every y/n question; a "save current configuration" question is now
answered "n" first (as `boot system flash primary` already did), because "y" would write
the old running configuration over the fetched file. (3) What the switch printed during
the load, and what UNDM answered, is recorded as an event; on a failed configuration step
the device output is recorded as for firmware. (4) A failed post-load check says that the
switch is not running the file and where to look (console during the start, `show logging`).

### D-053 An HTTPS-only 2930F file needs the certificate first: a hard requirement (2026-11-23)
Product owner: through the web page, loading the team's file fails if the HTTPS
certificate commands were not run first. On the bench, three UNDM loads without a
certificate subject (certificate step skipped, only a warning) came back with the
switch's previous configuration. A file report can now name project settings the file
requires (`required_settings`, generic; core code checks the project, not the vendor);
the 2930F inspector requires the certificate subject for HTTPS-only files. Plans for such
a file are refused until the subject is set (Project settings → HTTPS certificate), and
the check is repeated when the run starts. Earlier warning-only behaviour (D-044) is
replaced for these files.

### D-054 2930F load: a silent session after the transfer means "restarting" (2026-11-23)
Bench, first load with the certificate: the switch took the file and restarted by itself,
but the SSH session neither closed nor printed anything. UNDM treated silence after the
transfer as "still writing" and would have waited for the whole transfer timeout (40
minutes). Now silence is expected only while the transfer is in progress; once it is
complete, silence for `question_timeout` with no unanswered question ends the wait and the
load is reported as restarting. "Unanswered" means text printed after UNDM's last answer
(a switch does not echo the "y" it was given). The wait for the switch and the checks after
it (serial number, hostname from the file, the file's lines) prove the result.

### D-055 Restarts are announced and visible; the configuration after a change is kept (2026-11-23)
First fully automatic 2930F file load on the bench (succeeded). Product owner: people must
see that the device is restarting and be patient, and be able to look at the configuration
after a deployment. (1) Drivers may give a `restart_notice` for an apply that restarts the
device; it is an event before the apply ("loading the file: … expect 1-2 minutes …").
(2) The plan page shows the latest step with its age and, while a device restarts, a
"please wait" banner with a timer and "do not power it off or unplug it". (3) The 2930F
load ends its wait as soon as the switch prints "Rebooting switch" (verified wording,
below) instead of after a quiet period. (4) After verification (passed or failed) the
running configuration read back from the device is stored as a version ("after
deployment …", `deployment_targets.after_version_id`, migration 33f472692b47); the plan
page offers "View configuration after deployment" and "Compare with what was sent".
(5) Verification warnings are grouped (one line per distinct text with a count).
Wording seen on the bench (2930F, WC.16.10.0025) for `copy tftp startup-config`:
"Device may be rebooted, do you want to continue [y/n]?", "TFTP download in progress.",
"Rebooting switch..."; the SSH session then stays open and silent.

### D-056 From a configuration to a deployment: "Deploy this version…", not a second plan form (2026-11-23)
Product owner asked for a way from the Configuration Studio to deployment. Chosen: a
contextual action on the version being viewed ("Deploy this version…", generated or
imported versions; disabled with the reason for a file that cannot be applied) that opens
the Deployment Center's plan form with the device and that version already chosen.
Rejected: a deployment tab inside the studio, which would duplicate the plan form and its
checks (file kind and apply mode, required project settings, secrets, login after
loading, approval). Nothing reaches a device until the plan is validated, approved and
executed. Links go both ways: the studio links to the device page and to the Deployment
Center for the device; a plan's targets link "configuration sent", "backup before" and
"after deployment" to the studio (`/configurations?device=…&version=…`).

### D-057 Console bootstrap may erase a preconfigured switch first, on explicit request (2026-11-23)
Product owner: BH-DMZ 2930F units arrive preconfigured (hostname, site configuration and a
manager password that is not the approved one; the same preconfigured login on all units).
The bootstrap failed at `enable` ("Unable to verify password"). Decision (product owner,
asked with alternatives): UNDM erases such a switch instead of the technician doing a
manual reset. This widens D-025 for one explicit case and is written into CLAUDE.md.
Safeguards in addition to D-025's: an opt-in "erase its configuration first" option; the
switch's current login comes from a saved credential (never shown or logged); UNDM logs in
with it and refuses, erasing nothing, unless the hostname the technician typed equals the
name in the switch's prompt; a switch that already looks factory default is not erased;
the configuration read before the erase stays in the transcript; `erase startup-config`
(vendor CLI documentation; confirmation wording **not yet seen on the bench**) is answered
only for a y/n question asking to continue/proceed ("n" to a save question), any other
question stops the run unanswered; UNDM waits up to 7 minutes for the restart, then sets
the switch up as new with the device's (approved) login and bootstraps it as usual,
including the factory-default check and read-back. Audit: erase_existing, erased hostname,
name of the current login. The enable-level failure message now points to this option.
Amendment (2026-11-23, first bench run): after the erase the switch restarted but its
console stayed silent until a key was pressed (it senses the speed again), so the run
waited its full limit. UNDM now waits 20 s, then presses Enter every 10 s until the start
of a login appears (up to 7 minutes), and hands that prompt to the normal login. If the
switch never answers, the result says that it was erased and to bootstrap it again
without erasing.

### D-058 The bootstrap gives a switch without a manager password the approved one (2026-11-23)
Bench (BH-DMZ unit after the erase, WC.16.10.0025): the unit asked for no manager
credentials and was left without a password, so SSH with the approved login failed.
The product owner set it on the console; the screenshot gave the exact dialogue:
`configure`, `password manager`, "New password for manager:", "Re-enter the new password
for manager:" (typed characters echoed as `*`), five notices that DHCP image/config
download, TR-69 ACS URL, the switch's own TFTP server and autorun are disabled once a
password is set, then `write memory` (accepted in configuration mode). The bootstrap now
does this itself when the switch asked for no password at login or enable, and the
device's attached login is user `manager` with a password: it answers exactly those two
questions in order ("Re-enter …" is checked first because it also ends like the first),
saves, and confirms by a `password manager` line in the configuration. The password never
enters the transcript. Other user names are not handled (the command sets the manager
account); the result then says "no manager password" with what to do. Re-runs do not set
it again (the switch then asks for the password).

### D-059 A device that restarts without closing the session is noticed by its SSH port (2026-11-23)
Lesson from the 2930F bench (D-054) applied to the FortiGate procedures, which wait
patiently after a transfer while the unit checks and writes the file (seconds to minutes),
without relying on FortiOS wording not yet seen on the bench: once the transfer is
complete and the session has been quiet for `question_timeout`, UNDM checks the unit's SSH
port every 10 s; if it stops answering, the step ends as "is restarting (its SSH port
stopped answering)" and the usual wait for the unit, identity check and verification
follow. A unit that stays silent with its port open is still reported as "neither
restarted nor returned to its prompt". The base restore also announces the restart
(`restart_notice`).

### D-060 A login that reaches no prompt is explained with what the device showed (2026-11-23)
Bench, first FortiGate 101F contact: Test connection ended with Netmiko's "ReadTimeout:
Pattern not detected: 'to accept|[#$]'" — the login was accepted but no command prompt
followed (on a new FortiGate most likely the forced admin password change; to be
confirmed). The SSH drivers now record what the device prints while the session is
prepared (in memory only; Netmiko scrubs the password, UNDM redacts again; the recording
stops once the prompt is reached) and report "Logged in, but the device did not show its
command prompt; it showed: …" with platform advice (`prompt_hint`; FortiOS: set the
approved admin password once by hand, then retry).

### D-061 Vendor checksums: SHA-256 or SHA-512, added at upload or later; MD5 refused (2026-11-24)
Bench: a FortiOS image uploaded without a checksum stayed "not verified" and could not be
approved; Fortinet publishes MD5 and SHA-512 for FortiGate images, not SHA-256 (Fortinet
community: "How to verify downloaded firmware checksum"). The repository now accepts a
vendor checksum of 64 hex characters (SHA-256) or 128 (SHA-512); both hashes are computed
during the upload. An uploaded image can be verified later ("Add vendor checksum…",
`POST /api/firmware/images/{id}/checksum`): the stored file is hashed and compared; a
mismatch is refused and its audit record kept. MD5 is refused with an explanation: it
cannot show that a file is genuine. New column `firmware_images.vendor_sha512`
(migration d75f9b5c5360).

### D-062 Approving an image without the vendor's checksum needs a written reason (2026-11-24)
Bench: the FortiOS 7.6.5 image for the 101F was uploaded without a checksum, and the
product owner could not obtain Fortinet's SHA-512 (the checksums are behind the support
portal). Product owner decision: allow approval without the checksum. Rule: an image whose
checksum was not matched can be approved only with a written reason (at least 10
characters, e.g. where the file came from); `POST /api/firmware/images/{id}/approve` with
`{"unverified_reason": "..."}`. The reason and the approver are stored with the image
(`firmware_images.unverified_reason`, migration 6cd026e18a31) and recorded in the audit
log (`integrity_verified: false`, `unverified_reason`). Wherever the image is used it stays
marked: the repository shows "not verified · approved with reason" (reason in the tooltip),
the planner labels it "NOT VERIFIED" and shows the reason, the compatibility check returns
a warning instead of an error, and every firmware plan with it carries a warning event
naming the approver and the reason (audit `image_verified: false`). The vendor's checksum
can still be added later, which makes the image verified. Without a reason the approval is
refused as before. Everything else about firmware plans (maintenance window, second
approver, firmware safety switch) is unchanged.

### D-063 A fetch still running is never mistaken for the end of the step, and is cancelled when UNDM ends it (2026-11-24)
Bench, first FortiOS firmware run (101F v7.2.6 → 7.6.5, image approved under D-062): after
"y" the unit printed "Please wait...", "Connect to tftp server <PC> ..." and a line of '#'
progress marks. The FortiOS prompt pattern (any line ending in '#') took that line for the
prompt; five seconds later the step failed as "Transfer incomplete (5581824 of 101271832
bytes)" while the unit was still fetching. Worse, the TFTP server did not stop a transfer
that was under way when the job ended (it only refused new requests), so the unit could
have finished the fetch and installed the image after UNDM had reported "rolled back".
Changes:
- FortiOS prompt: the line must hold something besides '#' (a line of progress marks is
  not a prompt).
- `_dialogue(prompt_ok=...)`: while the device's fetch of the offered file is under way,
  no prompt is accepted; it is checked again with the next output or while quiet.
- TFTP server: a transfer under way is cancelled (TFTP error "Transfer cancelled by the
  server", record "cancelled by UNDM: ...") at the next block once its file is withdrawn
  or the server stops; a block already sent is still acknowledged, so a fetch that has
  just ended stays complete.
- FortiOS procedures withdraw the file as soon as the exchange ends, before deciding the
  result, so a step reported as failed cannot complete later. `FileServer.withdraw`.
Confirmed the same day: the unit finished that fetch after UNDM had closed its SSH
session, installed 7.6.5 and restarted, so the plan's "rolled back" record is wrong.
Regression tests: the fake FortiGate now fetches in the background and prints the bench's
lines and '#' marks; the old code fails that test with the bench's result. Still unknown
(Q-39): what the unit prints when the fetch ends, and what it does when the TFTP server
cancels a fetch or the SSH session closes during one.

### D-064 After a clean file check, a returning FortiGate prompt means "wait for the restart" (2026-11-24)
Bench, first base restore (101F v7.6.5): after "y" the unit printed "Please wait...",
"Connect to TFTP server <PC> ...", "Get file from TFTP server OK.", "File check OK." and
then its prompt (twice). UNDM concluded "did not accept it: it returned to its prompt
without restarting" three seconds later and stopped. FortiOS prints the prompt before it
restarts. Rule now: when the whole file was fetched, "y" was answered and the unit's
answer has no error-looking line, a returning prompt starts a wait of up to 180 s
(`restart_grace`) for the restart, i.e. the unit closing the session or its SSH port
stopping answering (checked every 10 s). A restart then continues as before (wait for the
unit, identity, verification of hostname/VDOM/version). An error-looking line ends the
step at once as "did not accept it"; no restart within the grace is reported as "fetched
and checked ... but did not restart within 180 s" with the unit's text. Applies to image
and configuration fetches alike. Regression test: the fake FortiGate prints the bench's
wording and its prompt before restarting; the old code fails it with the bench's result.

### D-065 After a restart, a login problem gets a clear instruction and time for a person (2026-11-24)
Bench (product owner): the FortiGate base file sets its own admin password; logging in
with it after the restore, the unit demands a new one ("Your password does not conform to
the password policy", rules: 12 characters, one upper case, lower case, number and special
character) and the team sets the approved password again. While waiting for a device after
its restart, UNDM now tells a login that is accepted without reaching the prompt, or
refused, apart from an unreachable device (`login_accepted` / `login_refused` from the SSH
drivers). On the first such answer it emits one warning with what to do and allows a
further full wait (30 × 20 s) for a person. With a login after loading in the plan, UNDM
keeps using it (accepted logins do not fail, so the unit is not provoked into a lockout)
until it is refused, then tries the device's previous login once; if that works the device
keeps it (no `device.credential_changed`). Failing that, the step ends with "the device
answers after its restart, but no login reached its prompt".

### D-066 A demanded password change is answered with the device's approved login (FortiOS) (2026-11-24)
The product owner supplied the FortiGate's SSH CLI text of the demanded change: "You are
forced to change your password. Old password:", "Verifying password...", the policy
("Your password doesn't conform to the password policy enforced on this device. ... New
password must conform to the following policy: minimum-length=12 upper-case-letter=1
lower-case-letter=1 number=1 non-alphanumeric=1"), "New Password:", "Confirm Password:",
"Verifying password...", "Welcome!" and the prompt. During the wait after a restart, when
the plan names a login after loading (the base file's password) and the device has its own
login (the approved one), the FortiOS driver logs in with Netmiko's own steps
(`auto_connect=False`: connect, then the dialogue, then Netmiko's session preparation) and
answers exactly these questions, each at most once: old = the login after loading, new and
confirm = the device's own login. Anything else ends the login with the unit's text
(passwords removed) and the D-065 instruction; a question asked again (new password not
accepted) is never answered twice. Success needs independent evidence: UNDM logs in again
with the approved login before it continues (identity, verification). The device keeps its
approved login; the change is audited as `device.password_set` (no password values). Only
the drivers that know the questions act on the offer (`answers_password_change`); others
leave the change to a person (D-065).

### D-067 Text read during the login dialogue is handed back to Netmiko (2026-11-24)
Bench, second base restore with v39 (101F v7.6.5): the restart after "File check OK." and
the prompt was recognised (D-064 confirmed on hardware); after the restart the unit
demanded the password change over SSH and accepted UNDM's answers (the base file's password
was refused afterwards). Over SSH it showed "... New Password:", "Confirm Password:",
"Verifying password..." and then its prompt, without the "Welcome!" seen in the CLI capture.
But every login on that path then ended in a Netmiko ReadTimeout, also the plain login with
the approved password, and the plan seemed stuck: Netmiko's FortinetSSH prepares the session
without pressing Enter first (`_try_session_preparation(force_data=False)`), and waits for
the prompt the unit printed by itself, which UNDM's dialogue had already read. Fix: the
dialogue hands what it read since its last answer back to Netmiko (`_read_buffer`, the
buffer Netmiko itself uses for unread text). The fake connection now behaves like
Netmiko here (prompt must still be readable), and three tests fail with the old code as on
the bench. Also: if a password change succeeded but the prompt is still missed, the driver
switches to the new login anyway (`password_changed` on the failure), and every further
attempt in the wait shows an event ("still waiting for a working login (attempt N of M)").

### D-068 FortiOS "new entry '…' added" is counted, not listed as a warning (2026-11-24)
Bench, first site script on a 101F v7.6.5 (1784 statements, every one accepted): 192
messages were listed as warnings, 191 of them FortiOS's normal answer to `edit` of an
entry that does not exist yet ("new entry '<name>' added"). They hid the one expected
warning (the bare `end` before the first block). A reply that is exactly that line, after
an `edit`, is now counted ("N new entries created") instead of listed. Anything else is
listed as before; error-looking replies still stop the script.

### D-069 The FortiOS save mode is checked, not assumed (2026-11-24)
Bench (Q-40): on the multi-VDOM unit `get system global | grep cfg-` fails at the top
("command parse error before 'global'") and inside `config global` shows
"cfg-save             : automatic". The FortiOS save step now reads it there after every
load: automatic → "saved automatically (cfg-save automatic, checked)" with a note event;
manual or revert → the step fails with what to do (save on the unit before it restarts;
UNDM has no save command for these modes yet); unreadable → success that says it was
assumed, never "checked". The orchestrator now shows the save step's notes as events.

### D-070 A FortiOS site file over an existing site configuration is cautioned before approval (2026-11-24)
Bench: a corrected site file run over the earlier site configuration stopped at line 918,
"Cannot change 'extintf' while the VIP entry is used. Command fail. Return code -23", after
879 of 1784 statements. FortiOS protects objects in use, so a site script cannot simply be
run again over itself. Drivers may now add a caution to a merge preview
(`merge_rerun_note(already, checked)`); FortiOS does when at least two thirds of at least 20
checked lines are already on the unit (first site run on the bench: about a quarter;
second: about nine tenths): restore the base file first, then load the file. The refusal
"Cannot change … while … is used" now carries the same advice. Other platforms add no
caution, since a mostly unchanged merge is a normal update there. Re-running from a clean
base is done with UNDM alone: the base plan (replace), then the site plan.

### D-071 Staging plan: base file, then site file, as one plan (2026-11-24)
Product owner request after D-070: one plan that always restores the base file before the
site file, so a site file can never land on an earlier site configuration. Built from the
existing plans rather than a new kind of run, so every safeguard applies unchanged
(validation, preview, preflight with identity check, backup, verification, revisions,
login after loading, password change, secrets, policy switches, device locks, Stop):
- `POST /api/projects/{id}/staging-plans` {device, base version, site version, login after
  loading for the base, secret credentials for the site} creates two linked plans
  (`deployments.staging_id`, `staging_step`; migration 8f9754b6c029): step 1 replace with
  the base file, previewed now; step 2 merge with the site file, whose preview is deferred
  to its run ("preview deferred: it is made at the run, after step 1 has restored the base
  file"): before the base restore the comparison would be meaningless. The site file is
  checked for merge before anything is created; if step 1 fails its preview, step 2 is
  cancelled with the reason.
- One approval (`/approve`) covers every step awaiting it; `/execute` (background by
  default) runs the steps that have not succeeded, in order; a step that does not succeed
  ends the plan and the later steps are cancelled with "not run: step N ended <state>".
  The steps share one Stop signal (`/stop`), so a stop also keeps later steps from running.
- A later step run on its own (its own page) is refused until the steps before it have
  succeeded.
- UI (now): Plans → New plan → "More plan types" → "New staging plan (base file, then site
  file)", and a configured FortiGate's menu → Load a new configuration… (D-144); a staging page
  with both steps, Approve both steps, Execute, Stop; each step's page links back to it.

### D-072 FortiOS replies: control codes, a repeated statement and the VDOM note are not warnings (2026-11-24)
Bench, corrected site file on a clean base (v41, 1784 statements, every one accepted): of
six warnings, three were empty (terminal control codes only), one was the statement itself
(it holds a double space, so the echo removal missed it) and one was "current vf=root:0",
FortiOS's note on entering a VDOM. Replies now drop control codes and any line that only
repeats the statement (spacing ignored), and "current vf=<name>" is not listed. Everything
else is listed as before; error-looking replies still stop the script.

### D-073 First login on a new unit is an approved plan (2026-11-24)
Product owner: the first login of a new FortiGate (admin with an empty password, then a
demanded new password) must not be done by hand. Setting a password changes the device, so
it goes through the deployment lifecycle (no new exception to the CLAUDE.md rule): a plan
of kind `first_login` for one device (`POST /api/projects/{id}/first-login`; Deployment
Center → "First login on a new unit"; or "New unit: start with the first login" in the
staging plan, which then runs first login → base → site).
- Validation: the driver must declare `FIRST_LOGIN_SETUP` (FortiOS) and the device must
  have its own login, whose password is the one set.
- Preview (read-only): log in as that user with an empty password through Netmiko's normal
  path, which sends nothing at FortiOS's login (D-067); the unit's text is recorded and
  nothing is answered. The empty password refused (not a new unit) or reaching the prompt
  without a demand fails the plan; nothing is changed.
- Run after approval: preflight repeats the probe; the backup step records that a new
  unit shows no configuration before its first login; deploy logs in with the empty
  password and answers only the known questions (D-066: old = empty, new and confirm =
  the device's login); verification logs in afresh with the device's login and reads its
  facts. Audited as `device.password_set`. A change that does not complete ends as
  recovery required with the unit's text.
- The SSH wording of a factory unit's first login is not yet seen (Q-41): the questions
  answered are those captured after the base restore. Different wording stops the step
  with the unit's text, and nothing is guessed.

### D-074 Black Box LIG1014A over SSH: read-only driver from the switch's own output (2026-11-24)
Bench, factory-default LIG1014A v00.01.00 (Q-28 answered): SSH as `admin` with the empty
password lands at a bare `#` prompt, with no password demand; `show version` gives
`MAC Address`, an empty `Serial Number`, `System Name`, active and alternate images, and
`Board Type`, `Port Count`, `Software Version`; `show running-config` starts with
"Building configuration..." and ends with `end`; `copy ?` lists `tftp://server/path-and-
filename` (also `flash:`, `ftp://`), `running-config` and `startup-config` as sources, with
file names of letters, digits, `.`, `-`, `_`, at most 63, not starting with `-`;
`reload ?` lists `cold` and `defaults` (factory settings without restarting).
Driver `ssh.blackbox.lig1014a` (experimental), capabilities SSH and backup only:
- Netmiko type `generic` (sends nothing at login), so no paging or terminal command whose
  syntax is unconfirmed is ever sent; every command is read by UNDM up to the prompt (a
  bare `#` would end Netmiko's default read at the first `#` of the output).
- Facts from `show version`; the unit reports no serial number, so its base MAC address
  is its identity (`serial_number` carries it, `extra.identity` says so) and is what UNDM
  compares after a restart.
- Backup = `show running-config` without the banner; a read that does not end with `end`
  (for example stopped at a page break) is refused, never stored.
- Loading the team's file is not offered (plans are refused at validation) until the bench
  confirms: the destination of `copy` with a TFTP source, what `reload cold` asks, and
  whether SSH is allowed by the file's `access management` (Q-42, Q-27).

### D-075 Older SSH methods for the LIG1014A only; paramiko 3.5 (2026-11-24)
Bench: UNDM's Test connection to the LIG1014A failed with "Incompatible ssh peer (no
acceptable host key)" while PuTTY logged in from the same PC: the key exchange was agreed,
but the switch offers no host key type that paramiko 5.1 still has (5.x removed the SHA-1
key exchanges and the `ssh-rsa` and `ssh-dss` host keys; 4.0 keeps `ssh-rsa` but not DSA;
3.5.1 keeps both). The probe could not read the switch's offer (it closed new connections
then, probably while its few SSH sessions were taken), so the version that covers both
possibilities is used: `paramiko>=3.5.1,<4` (Netmiko 4.8's own minimum is 3.5.1).
Scope: every SSH driver passes `disabled_algorithms` for the SHA-1 key exchanges and the
`ssh-rsa`/`ssh-dss` host keys, which is what paramiko 5 gave them (the 2930F was validated
that way), except the LIG1014A driver (`legacy_ssh_algorithms = True`) and FortiOS, where
Netmiko's FortinetSSH keeps choosing the key exchanges itself as on the bench 101F. Even
for the LIG1014A the older methods are only used if the switch offers nothing newer.

### D-076 LIG1014A: long output continues at the switch's own page prompt (2026-11-24)
Bench with paramiko 3.5.1 (D-075): Test connection works; Retrieve information and Back up
stopped at the switch's page prompt "-- more --, next page: Space, continue: g, quit: ^C"
(Q-42 (2) answered: output is paged). The driver reads each command itself; at exactly that
prompt it presses `g`, the switch's own option for the rest without further pauses, and
removes the prompt and the characters a terminal uses to erase it (CR + spaces + CR,
backspaces, ANSI sequences), so a backup keeps each line's indentation. Nothing else is
answered; more than three pauses for one command, or silence without the prompt, ends the
read with the switch's text, and a backup that does not end with `end` is never stored. No
paging command (whose syntax is unconfirmed) is sent. The old reader fails the new test
with the bench's message.

### D-077 LIG1014A: the team's file is loaded by TFTP into the startup configuration, then `reload cold` (2026-11-24)
Bench, factory unit (Q-42 (1) and (3) answered): `copy tftp://<pc>/<file> ?` lists
`<url_file>`, `running-config` and `startup-config` as destinations; `reload cold` asks
nothing, prints "% Cold reload in progress, please stand by." (the prompt still follows) and
the session closes; error replies start with `%` ("% Invalid word detected at '^' marker.",
"% Incomplete command."). Procedure (replace mode, complete file only):
1. the file is offered on UNDM's TFTP server to this switch only, under a name the switch
   accepts (`undm-<hash>.txt`), and the switch runs `copy tftp://<pc>/<name>
   startup-config`; no prompt counts while the fetch is under way, and the file is withdrawn
   as soon as the exchange ends (D-063);
2. the whole file must have been fetched, and a `%` line in the answer stops the step: the
   switch is not restarted;
3. `reload cold`: the reload line (not the prompt after it) or the closed session is the
   restart; a switch that does not restart is reported (the file then takes effect at its
   next restart);
4. the usual wait, login after loading (the approved password the file sets), identity by
   MAC address, then verification: the name must be the file's hostname; how many of the
   file's lines `show running-config` shows is reported, with up to ten missing lines as
   warnings (the switch may show some lines differently: to be learnt from the first run).
Saving is not needed: the file was loaded as the startup configuration. Merge mode is not
offered. Not yet run on hardware; whether the file's `access management` still lets SSH in
afterwards (Q-27) decides whether step 4 can log in.

### D-078 LIG1014A load: "Import Done!" is the evidence; its '%' progress lines are not errors (2026-11-24)
First load on hardware: the switch fetched the team's file and answered "% Loading /<file>
from TFTP server <pc>", "% Saving 5997 bytes to flash:startup-config", "Import Done!
Configuration will become active after reboot!". UNDM (D-077) took the first `%` line for a
refusal and stopped before `reload cold`, so the file was in the startup configuration but
the switch still ran its factory configuration. Now the switch's own confirmation is the
evidence: "Import Done!" must appear; the "% Loading … from TFTP server" and "% Saving <n>
bytes to …" lines are progress; any other `%` line is a refusal. The saved byte count is
compared with what UNDM sent (reported, not a failure, as the switch may store the file in
its own form), and the switch's lines are kept as events. The fake switch prints the
bench wording; the old code fails that test with the bench's message.

### D-079 LIG1014A: first complete load passed on hardware; VLAN lists compared as sets (2026-11-24)
With v50 the team's file was loaded end to end on the factory LIG1014A: "Import Done!",
`reload cold`, the switch answered again after 29 s (first attempt), same MAC address,
login with the approved password (kept for the device), name as in the file, 191 of 192
lines shown. Q-27 answered: the file's `access management` ("web telnet" from VLAN 222
192.0.2.0–254) still lets SSH in from the PC on port 1/3. The one line "not shown",
`vlan 168,222,1001,1006`, is listed in the switch's own form; `vlan` list lines are now
compared as sets of VLANs (ranges understood), so a VLAN that is really missing is still
reported.

### D-080 LIG1014A firmware: `firmware upgrade tftp://<pc>/<file>`, then the switch's own restart (2026-11-24)
From the switch's help (Q-42 (4) answered): `firmware ?` lists `swap` ("Swap between Active
and Alternate firmware image", no arguments) and `upgrade`, whose argument is a URL
`<protocol>://[<user>[:<password>]@]<host>[:<port>][/<path>]/<file_name>` with the same
file-name rules as `copy`. What the upgrade prints, whether it asks anything, which slot it
writes and whether it restarts by itself are not known yet, so the driver learns them
safely: the image is offered by TFTP to this switch only (under its own name if the switch
accepts it, else `undm-<hash>.dat`); nothing is answered; no prompt counts while the image
is fetched; the whole image must arrive; a `%` line other than progress is a refusal; the
restart must come from the switch (session closed, or SSH port down; after a clean return
to the prompt UNDM waits up to 180 s for it). Then the firmware orchestrator's usual wait,
identity (MAC address) and check that the active image runs the new version. If the switch
returns to its prompt and does not restart, the step fails with its text and both image
slots: UNDM sends no `firmware swap` and no `reload`, because which image they would start
is not known. Firmware page: platform "Black Box LIG1014A" (`blackbox_lig1014a`). Not yet
run on hardware.

### D-081 LIG1014A firmware upgrade passed on hardware; device text shown for firmware steps (2026-11-24)
With v52 the bench unit was upgraded v00.01.00 → v00.01.01: the switch fetched the 5.5 MB
image, wrote it and restarted by itself about 4½ minutes after the command (its SSH port
stopped answering), answered again after 26 s (same MAC address) and runs v00.01.01. No
`firmware swap` or `reload` was needed. The pre-upgrade backup comparison reported two lines
of the team's file no longer shown afterwards: `ip http secure-server` and `ip http
secure-redirect` (Q-44). Staging order for this switch: firmware first, then the team's
file. The firmware orchestrator now also shows what a driver reports the device printed
during a step (as configuration loads already did).

### D-082 Safety switches can be changed in Settings → Safety (2026-11-24)
Product owner decision (Plan A, A1b): colleagues must be able to switch real-device changes
on and off without editing `backend\.env`. `services/safety_settings.py` keeps three switches
in `settings.json` in the data folder: `enable_real_device_writes`,
`enable_real_device_firmware`, `firmware_require_separate_approver`. Defaults are unchanged
(off, off, second approver on; rule 1). `GET /api/policy` reports the switches in force and
which are `locked`; `PUT /api/policy` changes them, records one `policy.change` audit event
per switch that really changed (actor, before, after), logs a warning, and answers 409 for a
switch fixed by the start-up settings (an `UNDM_*` variable or `.env` line wins, as before).
Production switches are not accepted (422): UNDM changes production devices only when its
start-up settings say so. The settings in force are read for every request and when a queued
plan builds its service, so turning a switch off stops an approved plan that has not started.
A damaged file counts as empty (everything off). The UI asks for a confirmation ("the devices
are spare units on an isolated bench") before a switch moves to its less safe position, not
for the safe direction. Refusal texts now name Settings → Safety instead of variable names,
and the second-approver refusal says how to proceed.

### D-083 Plain words and a work-ordered navigation (2026-11-24)
Plan A, A1a + A2: one glossary in the UI (`frontend/src/services/labels.ts`): a *device*, a
*system* (internally a project), a *plan* run in steps (internally a deployment), a *login*
(internally a credential reference), *file* (configuration). States, drivers, platforms,
fact keys, capabilities and audit actions are shown in words; internal ids stay visible only
under "Technical details". Navigation: Home, Systems, Devices, Files, Firmware, Console
setup, Plans, Advanced (Topology, Audit log), Settings; page titles match. Texts that were
wrong are corrected: the Firmware page lists the three real upgrade procedures (2930F,
FortiGate 101F, LIG1014A — experimental, each run on bench units); the Console setup page
says a FortiGate gets its password from a First login plan and a LIG1014A needs no console
setup; the Home page lost "Firmware Manager is planned for Phase 7" and shows what is
waiting for the user; the "port 8000" error text is gone. API paths and stored values are
unchanged.

### D-084 Feedback and confirmations: errors stay visible, one confirmation dialog (2026-11-24)
Plan A, A1c. An error from an action inside a dialog is shown in that dialog (it stays
open), not only in a passing message. Other errors stay on screen until closed and offer
"Copy details" to pass the text to a colleague. One confirmation dialog (`useConfirm`)
replaces `window.confirm` and the missing confirmations: cancel a plan, retire or delete a
firmware image, delete a login, delete a system (its name must be typed). Deleting a system
now also removes its logins' passwords from the credential store (before, they were left in
Windows Credential Manager); the audit event counts them (`stored_logins_removed`) without
any value. Layout: every table scrolls sideways inside its card, fields wider than 320 px
shrink on narrow screens, one top-level heading per page, status badges carry an icon as
well as a colour, the plan form's mode switch and the topology link mode have labels, and
configuration versions can be chosen with the keyboard. Checked at 390 px and 1280 px: no
page scrolls sideways.

### D-085 "Stage a system" wizard on a generalised staging engine (2026-11-24)
Plan A, A3 (product owner decision: guided staging wizard). Engine: a staging plan is now any
sequence of 1–8 steps for one device — `first_login`, `firmware`, `configuration` — made by
`POST /api/projects/{id}/device-staging` (`DeploymentService.create_device_staging`). Every
step is checked offline before any is made (inputs present, file fits its mode, the mode
taken from the file's kind unless given, secrets and login-after valid, image approved and
compatible, safety switches); a first login may only be the first step. Steps after the
first are previewed at their run, because earlier steps change the device; this now applies
to firmware steps too (the running version is read at the step's preflight; on a new
FortiGate it cannot be read before the first login). Approving a staging plan with a
firmware step needs a maintenance window (`POST /api/staging-plans/{id}/approve` takes
`window_start`/`window_end`); the second-approver switch applies as for any firmware plan.
`GET /api/projects/{id}/staging-plans` lists a system's plans with their device and step
states. The base+site endpoint (D-071) is unchanged. The console setup of the 2930F stays
its own action (CLAUDE.md exception, D-025/D-057); the wizard asks for it before the
switch's plan can be made. No new device-changing path.

Wizard (`/stage`, `/stage/{system}`): 1 system and its four devices by role (FortiGate 101F,
Black Box LIG1014A, two 2930F; found by name, then bench address, then order; missing ones
added with the bench defaults of `staging-run-design.md`, real or simulated); 2 files and
firmware per device (import a file in place, what UNDM found in it, tunnel-key values from
logins, login after loading; first login offered only where the driver supports it); 3
bench check (cabling, PC addresses, safety switches, console setup status, Test connection);
4 run board (one card per device: make the plan, approve, run, stop, follow; expected step
durations); 5 report (per device: firmware and identity read last, each step's result, start,
duration, approver, warnings; print or save as HTML). Choices are kept in the browser only;
the plans made are the record. The simulated FortiGate now also restores a base file, so the
whole run can be practised on simulated devices (no statement about real units). Messages
moved to the top centre so they never cover a page's buttons (bottom right hid
the wizard's Next, top right the plan's Run). Catalog notes for the
FortiGate 101F and 2930F brought up to date with the bench results.

### D-086 Page-by-page fixes (2026-11-24)
Plan A, A4, from the audit of every page: a device can be deleted from its page (its name
typed to confirm; the device itself is untouched); Add device checks the address (IPv4,
IPv6 or host name; no port or prefix length) and suggests the bench address for the model;
the firmware planner says why "Create upgrade plan" is not available yet and shows drivers
and platforms in words; the configuration plan form has column headings, always starts
from a real file choice (the one UNDM would take) so the file's needs are always shown, and
takes the apply mode from the chosen file's kind (shown, not silently changed; files of
both kinds in one plan are refused with a reason); audit details are shown as named values
(raw JSON one click away); the topology has a legend and an "Add link…" dialog that works
without dragging; a plan's page shows its latest 40 events with the earlier ones one click
away, warnings marked, and the staging note no longer assumes base and site files.

### D-087 Export and import of a system (`.undm`) (2026-11-24)
Plan A, A5 (product owner decision: each colleague runs their own copy and shares prepared
systems by export/import). `GET /api/projects/{id}/export[?include_firmware=true]` gives
one zip: `manifest.json` (format `undm-system-package`, version 1, who and when) and the
files it lists with their SHA-256: the system's settings, its devices as entered (no
retrieved facts, no plans or history), the names of its logins (never a user name,
password or key), its imported and generated configuration files, its topology and, on
request, the approved firmware images that fit its models. Backups are not exported (they
hold a device's running configuration). The team's files are exported as written and can
hold passwords (Black Box base64): the package is confidential, and the Export dialog says
so. `POST /api/systems/import` checks everything before creating anything: zip and format
version, every listed file against its checksum, plain file names inside the package (no
paths), sizes, driver ids known to this copy, links and files pointing at listed devices,
a free system name (another one can be given). Logins are created by name without a
password (the dialog lists them: store them on the Logins tab); firmware images arrive
"uploaded", their vendor checksum re-checked, never approved. Both are audited
(`system.export`, `system.import`). Not yet: mapping a package's login to an existing login
of another system (logins belong to their system).

### D-088 Plans that need attention stop waiting once checked; deleting from lists (2026-11-24)
Product owner, on the Home page: eight "Needs attention" 2930F loads from the bench sessions
of 2026-11-23 (before the fifth run succeeded) were listed as waiting, forever: the state is
terminal and UNDM had no way to record that the device was checked. Now a plan that needs
attention keeps its outcome but no longer *waits* when (a) a later, real (not dry-run),
successful plan covered all of its devices, which changed and verified them again, or (b)
a person records a check with a note (`POST /api/deployments/{id}/checked`: a `checked`
event "device checked by <who>: <note>" and audit `deployment.checked`). Plan lists and the
plan page carry `needs_attention` and `attention_cleared` (`checked` or `superseded:<id>`).
Home lists only plans still waiting, and its all-time "Did not finish" count became "Needs
attention" (still waiting). No database change.

Deleting (product owner: "make it possible to also delete on this page and other similar
pages"): devices from the Devices list (row menu, or several at once with the word
"delete" typed), systems from the Systems list (name typed), and plans from the Plans list,
a system's Plans tab and the plan page (`DELETE /api/deployments/{id}`). A running plan
cannot be deleted. Deleting a step of a staging plan deletes the whole staging plan, so the
step order can never be bypassed. Every deletion is audited with what the plan was; the
devices themselves are never touched. The device-kind badge is no longer cut short in
narrow columns.

### D-089 One message vocabulary; the safety switches shown only where they matter (2026-11-24)
Product owner, on the header pills "REAL-DEVICE CHANGES ON / FIRMWARE CHANGES ON" (solid red):
review every banner and present them better. The inventory found 50 banners in 25 files in 8
colours with no consistent meaning (red for a normal bench state as well as for errors, long
explanations as permanent banners, the same safety text on five pages, empty lists as grey
banners). Now there are four kinds of message, each with one colour and icon, drawn only by
`components/Notice.tsx`:
- Problem (red): something is wrong or blocks you; the fix is the action.
- Caution (amber): a risk to weigh at the point of action.
- Status (blue while running, grey when settled, teal when it worked).
- Help is not a box: `Hint` (small dimmed text, "More" for the rest); empty lists use
  `EmptyState`.
A Vitest guard fails if any other file draws a banner. Product owner decision: the safety
switches left the header; `SafetyHint` shows their state in one quiet line only where it
matters (next to Approve/Run of plans and staging plans for real devices, the console setup
Run, the firmware planner, the wizard's bench check, a real device's page), with a link to
Settings → Safety; nothing for simulated devices. The plan page shows one outcome message (a
plan that needs attention carries "Mark as checked…" as its action); the Run dialog names the
real devices that will change.

### D-090 Bench log: one masked text per system instead of screenshots (2026-11-25)
For the first full bench run through the wizard (a new system: FortiGate 101F and LIG1014A
factory default, 2930F preconfigured), results come back as one text.
`GET /api/projects/{id}/bench-log?hours=48` (0 = everything; `services/bench_log.py`) lists:
- the UNDM version and the safety switches in force
- each device as last read: model, driver and maturity, status, the facts read
- each console setup: outcome, verified, saved, message, findings
- each plan, oldest first: kind, mode, staging step, state, approver, targets with
  versions and messages, and every event with its time, stage and status

It masks with the diagnostics sanitizer (IPs, MACs, serials, labelled names) and with
values that belong to the system:
- its name and site
- device names
- hostnames read from the devices or written in the plans' files
- serials, MACs and login names
- names typed for an erase
- people's names
- double-quoted names in event text (FortiOS objects)

A factory hostname equal to the model is kept, so the log still names the models. The
sanitizer no longer takes a bracket for a serial number after "serial number". The dialog
("Bench log…" on the system page and the wizard's Report step) shows the text before
Copy/Download, with "read it through before sharing". The export is audited
(`system.bench_log`, no content). Wizard texts:
- each role says which login it starts with (Black Box new unit: admin with no password,
  the approved login after loading);
- a 2930F's console setup hint mentions "erase first";
- the bench check reminds a lone stager to turn off the second approver for firmware.

Bench checklist: `vendor-support/staging-wizard-bench.md`.

### D-091 All four on one bench switch; two devices never on one address (2026-11-25)
The product owner asked whether all four devices can be staged at once and how the laptop
connects. Yes: one small switch, connected to nothing else, one cable per device (FortiGate
MGMT, Black Box port 1/3, 2930F A port 2 and B port 3 after their console setups), the PC
on 192.168.1.50/24 and 192.0.2.50/24. Both 2930F team files set 192.168.1.1, so B (on the
temporary 192.168.1.2) runs only after A is staged and unplugged.
- The wizard's Bench check shows a cabling table (cable, address now, address after its file,
  from `roles.ts`) and names the device that must go first when two end at one address
  (`addressTakenBy`). The run board shows the same caution on the waiting device's card.
- New driver hook `check_before_apply(config, mode)`: a check that changes nothing, run in
  the plan's preflight after the diff; a failed result fails the target in preflight, so the
  plan ends "failed, no device was changed". Generic in the orchestrator; the ArubaOS-Switch
  driver uses it for a complete file that moves the switch to a new address: if a TCP
  connection to that address on the SSH port succeeds, another device answers there and the
  load is refused before the certificate step or the file. Before, the file was loaded, the
  serial check found the other switch after the restart, and the plan ended Needs attention.
- The probe is UNDM's own check (no vendor command); a device that answers neither SSH nor
  TCP at that address is not detected, and the serial check after the restart stays.

### D-092 The wizard requires a login after loading where the file sets a new password (2026-11-25)
First full wizard run: both 2930F and the FortiGate (first login → firmware → base → site)
staged. The Black Box loaded its team file ("Import Done!", restart), then refused the
login for 10 minutes. The plan had no login after loading (no "from now on logging in with
the credential chosen for after loading" event), so UNDM kept the factory login while the
file had set the approved password. The wizard showed the field as optional with "Same login
as now", which is right for the 2930F (their console setup already gave them the approved
login) and wrong for a factory Black Box. Roles now say when a real device needs it
(`roles.ts` `loginAfter`: Black Box team file, FortiGate base file); `planSteps` lists it as
missing until chosen, so "Make the plan" stays disabled, and step 2 shows the field as
required with the reason. Simulated devices and the 2930F are unchanged.

### D-093 First full wizard run: results, and two bench log fixes (2026-11-25)
Results (bench log of the run):
- FortiGate 101F, factory default on v7.2.8: first login (Q-41 answered: "You are forced to
  change your password. Please input a new password. New Password:"), firmware 7.6.5 (image
  fetched, restart, back in about 2.5 minutes), base restore (the forced password change after
  the restore answered as in D-065), site script (1784 statements accepted, revision saved):
  one staging plan, every step succeeded.
- 2930F A (preconfigured): the first console setup erased it, then reached no command prompt
  on the console; the second was refused because the typed hostname no longer matched (the
  switch was already erased, nothing done); the third set it up. Already on WC.16.10.0025
  (primary and secondary), so its firmware step was skipped; its file loaded and verified.
- 2930F B (new, on WC.16.11.0001): approved downgrade to WC.16.10.0025 in both slots, then its
  file; it came back at the shared address with A unplugged, as D-091 asks.
- Black Box: firmware v00.01.00 → v00.01.01 succeeded; the file step ended Needs attention for
  want of a login after loading (D-092).

Bench log fixes:
- A FortiGate revision is named after its file (without the extension), and that name was
  shown in clear. The log now masks file names with and without their extension, and any name
  in "revision '…'".
- A failed console setup now keeps the last 1500 characters of its masked console transcript
  in its audit entry (passwords are never in the transcript), and the bench log prints them,
  so the next "Could not reach a command prompt" shows the switch's own words.

### D-094 Devices take their real hostname (2026-11-25)
Product owner: the wizard's placeholder names (`<system>-sw-a`) should give way to the real
ones, taken from the configuration file chosen for the device. When a non-dry-run plan is
made with a supplied (imported) file, the device is renamed to the hostname the file sets
(the driver's file report; FortiOS: `set hostname` in `config system global`), before any
connection. After the file is loaded and verified, the hostname the device reports is
compared again and wins if it differs. A hostname that is the model's factory name is not a
name; a name another device of the system has is not taken (`device.rename_skipped`). Audit:
`device.renamed` (from, to, source). The wizard finds its devices by the role it gave them at
creation (`device.role`), then by name and address as before, so renamed devices, and two
2930F at one address, keep their cards.

### D-095 Erase: UNDM reads the switch's name, the person confirms it (amends D-057) (2026-11-25)
D-057 made the person type the preconfigured switch's hostname. On the bench nobody knows it
without a terminal program, which UNDM is meant to replace. New read-only console action
(`POST /api/devices/{id}/provisioning/console-identify`): logs in with the switch's current
login, returns the hostname of its prompt and whether it holds configuration, sends no
configuration command, and does not answer a new switch's "configure the manager
credentials" dialogue (`ArubaOSSwitchConsole.read_only`). The page shows "The switch on this
console is X" with a checkbox "Yes, erase X"; the run sends that name, and `erase_existing`
still refuses if the switch on the console has another name at that moment. A switch found
at factory default or new is reported as such ("run the setup without erase"). D-057's other
safeguards are unchanged: explicit request, current login, device name typed for the run,
write switch, audit.

### D-096 A device is moved to a spare address, unsaved, to free its own (EXPERIMENTAL) (2026-11-25)
Both 2930F of a system end at one management address (D-091); unplugging the first by hand
worked but is a step to forget. The product owner asked for something that undoes itself
(a port that returns after 30 minutes). No timed command is verified for ArubaOS-Switch, so
none is used. Instead: new plan kind `free_address` (lifecycle: preview with the exact
commands, approval, backup, run, evidence) and driver capability `TEMPORARY_ADDRESS`,
implemented for ArubaOS-Switch only. The switch gets a spare address in its running
configuration (`vlan <id>` / `ip address <spare> <mask>`, the team's own console commands),
UNDM reaches it there and checks its serial number, removes the old address if the switch
kept both (`no ip address`; Q-45 asks which a real unit does), reads back, and checks that
the old address has gone quiet. `write memory` is never sent: the saved configuration still
matches the team's file, and the switch returns to its own address at its next power-on,
which shipping from the bench guarantees. No port is switched off.
- The wizard adds the step to the second switch's plan before its file step, when the device
  in the way can be moved (`planSteps`, `addressTakenBy`, spare address 192.168.1.3).
- Nothing answering at the first switch's address means nothing to move (off or unplugged):
  the step succeeds without a change, so the old manual way still works.
- The device keeps its own address on record; `observed_facts.extra.temporary_address` makes
  UNDM reach it at the spare one. It is cleared when a later plan finds the device back at its
  own address, or by "It was restarted" on the device page (no device contacted).
- A failed step ends Needs attention and says that a restart returns the switch to its saved
  configuration. The v61 check before sending a file stays as the last guard.
- The two addresses of a plan are kept in the target's from/to fields (no schema change).

### D-097 Backups as files on request; the report says when a system is complete (2026-11-25)
Backups stay in the database (`ConfigVersion` kind `backup`: before each change, and read back
after a load) and are shown on the device's Configurations tab. The product owner asked where
they are and chose download buttons over an automatic folder (a folder of device
configurations would need protecting). `GET /api/projects/{id}/backups.zip`: one folder per
device, one text file per backup named by UTC time, before/after and plan, a README that says
they are confidential; audited with counts only. "Backups…" on the system page; a download
icon on every row of a device's versions.

The first full system finished on the bench the same day (Black Box file loaded after its
login was corrected; Q-44 partly answered). The product owner asked how the process ends: the
Report step now says "All N devices are staged" with what is left to do (save the report,
download the backups, safety switches off, power off and label), or which devices are still
open. A system is complete when every device's latest staging plan has succeeded; UNDM
records no separate "completed" state.

### D-098 "Open SSH window": UNDM starts the PC's SSH program; it sends nothing itself (2026-11-25)
The product owner asked for Open → SSH / Web page on a device, as the reference tool offers.
A browser cannot start a terminal, and a terminal inside UNDM would let commands reach a device
outside plans and approvals. So `POST /api/devices/{id}/open-ssh` starts Windows' own SSH client
(OpenSSH, `ssh.exe`) in a new console window on the PC running UNDM, with `-p <port>
<user>@<address>` (the user from the device's login; the temporary address if one is set). The
password is never passed: the person types it. Arguments are a list (no shell) and checked
against strict patterns; simulated devices and requests not from this PC are refused; audit
`device.session_opened`. Bench units are reset and re-used at the same addresses, so, like
UNDM's own sessions, the window neither keeps nor checks host keys. What is typed in that window
is the person's own work, outside UNDM's plans and audit, as with PuTTY; the device-changing rule
(changes only through the lifecycle) concerns what UNDM sends. "Open web page" is a link to
`https://<address>`.

### D-099 One device menu, the system tree, watching devices, the device log, restart as a plan (2026-11-25)
Studied for workflow only from three screenshots of the reference tool (nothing copied; its
product-specific items such as zones, clusters, MAC filtering and audit scripts not taken over):
- **Device menu** (`DeviceMenu.tsx`) everywhere a device is listed, by "⋯" next to its name or
  right-click on its row: Open SSH window, Open web page, Copy address; Check information (reads
  the device and shows firmware, image slots, serial/MAC, hostname, with Copy); Test connection;
  Wait until it answers (checks every 10 s for up to 10 minutes, then tells); Back up now;
  Configurations and compare; Device log; Restart…; Console setup (2930F); Make a plan…; Delete.
  Items appear only where they apply (real or simulated, capabilities).
- **Restart** is a plan kind `restart` (preview with the command it sends, approval, backup,
  restart, wait until it answers with the same serial number, facts). New capability `RESTART`
  for drivers with a restart already run on hardware: ArubaOS-Switch `boot system flash primary`
  (the firmware procedure's restart; answers "n" to saving) and LIG1014A `reload cold` (the
  file procedure's restart). FortiGate: none verified yet (Q-47), so no Restart item. A device
  at a temporary address (D-096) is waited for at its own address and the note is cleared.
- **System tree** on the system page: the system, then Firewalls / Routers / Switches / Other,
  each device with its icon, reachability dot, tick box (shared with the table) and menu.
- **Watch devices** (per system, remembered in the browser): every 15 s,
  `GET /api/projects/{id}/reachability` tries a TCP connection to each device's management port
  (no login, nothing sent) and the tree and table show a dot.
- **Device log**: the device page's Activity tab becomes Log, from `GET /api/devices/{id}/log`:
  its audit entries and its plans' events, newest first, filtered (All, Plans, Console, Tests
  and reads), and copied masked (names, addresses, serials).

### D-100 A FortiGate license file is loaded through an approved plan (EXPERIMENTAL) (2026-11-25)
The project lead supplies a license file (already verified by the team); today it is uploaded on
the FortiGate's web page after staging. Fortinet documents a CLI way for hardware units
(FortiOS 7.2 "manual licensing for FortiGates in air-gap environments"):
`execute restore manual-license {ftp | tftp} <file> <server>`, with the warning that it
"will overwrite the current license and reboot the system". UNDM uses it with its own TFTP
server, like the image and base restores: plan kind `license` (preview with the command,
approval, backup, fetch, answer only that question with "y", wait until the unit answers with
the same serial number, read its facts), capability `LICENSE_FILE` (FortiOS driver; simulated
FortiGate for practice). Not yet run on 7.6.5 (Q-46): marked experimental in the dialog; after
it, the person checks the license status on the unit's web page (System → FortiGuard).
The file is stored for its device (`ConfigVersion` kind `license`, base64), never listed or
shown, kept out of system exports and backup zips; only its name, size and hash are audited.
UNDM does not check its content (the team does). Device menu: "Load license…" uploads the file
and makes the plan; the Report step reminds that a FortiGate's license is loaded from its menu.

### D-101 The erase dialog shows the login the switch gets after the erase (2026-11-25)
Bench: a 2930F preconfigured with the factory login (no password) was erased with that login
as "Its current login" (right), but the device's own login was the same factory login, so the
run was refused at the end ("attach the approved login"). The two logins mean different things:
the current login is used only to log in and erase; the device's own login is set on the switch
after the erase and must be the approved one. The erase section now shows "After the erase it is
set up with this device's login: X" with a link to change it, and refuses up front (button
disabled, reason shown) when the device has no login, its login has no password, or it is the
login being erased. `CredentialRefOut.empty_password` tells whether a stored login has no
password (never the value). The backend refusal says where to change it and that nothing was
erased.

### D-102 Console setup asks for both logins; a switch that keeps its password after the erase (2026-11-25)
Bench, second system: a 2930F preconfigured with a factory login was erased (`erase
startup-config`, confirmed, restarted), but its manager password survived: after the restart
the console asked "Username:" and refused the approved login ("Authentication failed. Please
verify that the username and password are correct." three times, then "Session Terminated").
A second run without erase showed operator level without a password and `enable` refusing the
approved password ("Unable to verify password"). On the first system's unit the erase had
cleared the passwords, so units differ (probably by how the credentials were stored).
Product owner: the console setup should take both logins. It now does, for every run:
- "Login it has now" (factory or preconfigured; empty for a new switch) and "Approved login
  (its login after the setup)", the device's own login, chosen right in the dialog.
- UNDM logs in with the approved login; when the switch refuses it, at the login or at
  `enable`, UNDM tries the login it has now, once (`ArubaOSSwitchConsole.fallback`), also
  after an erase. The transcript notes the switch.
- When the setup succeeds on the login it had, that login becomes the device's login in UNDM
  (audit `device.credential_changed`, reason "the switch kept its previous password") and the
  device is marked so that a complete-file plan requires "Login after loading" (the team's
  file sets the approved password); the wizard lists it as missing and the backend refuses a
  plan without it. The mark is cleared once a load reaches the switch with the approved login.
- No new command: changing an existing manager password on the console is not done, because
  its dialogue is not yet seen on hardware.
The simulator models the surviving password (`keep_passwords_on_erase`) with the bench wording.

### D-103 Console setup: the address is refused because VLAN 1 holds one by DHCP (2026-11-25)
Bench: a 2930F's console setup ended "Commands were accepted but the configuration read back
does not show the expected VLAN, port and address". The transcript shows the switch refused
`ip address` in the OOBM VLAN with "An interface with the same IP address or subnet or an
overlapping network … already exists", although its configuration had no other static
address. VLAN 1 asks for an address by DHCP on a factory switch; one of its ports was cabled
to the bench network, where a DHCP server gave it an address in the same network. Which
device served DHCP is not known (not checked).
- The switch's wording is now recognised as a rejection (observed text, not invented), so
  the setup stops at that command and quotes the switch.
- The message says what it means and what to do: unplug every network cable, switch the
  switch off and on (nothing was saved; this discards the leftover VLAN and the DHCP
  address), run the setup again, and plug its management port in only afterwards.
- UNDM does not remove VLAN 1's DHCP setting itself: that would add a command to the
  console bootstrap that the team's procedure does not have (D-025).

### D-104 Console setup: the port comes from the switch's role and is checked first (2026-11-25)
Bench: a new 2930F's console setup stopped at `untagged 83` ("Module not present for port or
invalid port: 83"); the free-text port field held 83 on a 48-port switch (ports 1-52).
- The console setup page starts, for a device added by Stage a system and with no saved
  settings, from its role's bench cabling: port 2 (switch A) or 3 (switch B) and the role's
  address (B: 192.168.1.2/24). A different port shows a caution; the field stays editable.
- Before any change, UNDM checks the port against the switch's own running configuration
  (the ports its VLANs list; factory: VLAN 1 `untagged 1-52`). A port it does not list is
  refused with the list, and nothing is sent. No model port table is assumed.
- Quotes of a rejected command no longer include the switch's prompt.- Amends D-103 after a second refusal on another switch (port 3, 192.168.1.2): the switch's
  refusal quotes only the address being set, so D-103's "VLAN 1 by DHCP" was a guess. On that
  refusal UNDM now reads the switch's `show ip` (read-only) and quotes the lines that hold
  an address in that network; the DHCP advice is given only when that line says DHCP.

### D-105 Logins, default logins and certificate answers for all systems (2026-11-26)
Product owner: every system of this project uses the same logins (the tunnel key included)
and the same 2930F certificate answers; entering them per system, then choosing them device
by device, is repetitive.
- **Logins for all systems**: `CredentialRef` without a system (`project_id` NULL,
  migration 2abfdc4c7344). Settings → For all systems lists, adds, sets and deletes them
  (`GET/POST /api/credential-refs`). A system's login list returns its own logins, then the
  shared ones (`shared: true`), so every picker offers them; the system page shows them
  read-only. A device, plan, secret or console setup may use its own system's logins or a
  shared one (`app_settings.usable_by`), never another system's. Shared names are unique
  among shared logins. Deleting a system keeps them; deleting one unassigns it everywhere.
- **Default logins per device** (`app_settings` table, `GET/PUT /api/settings/defaults`):
  FortiGate login / login after loading / tunnel key; Black Box login / login after
  loading; 2930F login / login it has now. Only shared logins can be defaults. Stage a
  system's **Add it** sets the device's login; **Use the default logins** fills devices with
  none; step 2 fills the login after loading and the site file's secret once (a cleared
  choice stays cleared); the console setup's "Login it has now" starts at the 2930F default.
  Simulated devices are left alone. Every choice stays editable per device.
- **Certificate answers for all systems** (`GET/PUT /api/settings/certificate`): used when a
  system has none of its own; a system can still override them (System settings tab).
- Existing systems keep their own logins and answers (product owner's choice); export lists
  shared logins by name and import matches them with this PC's shared logins of that name.
- Audited: `credential_ref.create` (with `shared`), `settings.defaults` (login names only),
  `settings.certificate` (whether set). No password ever leaves the credential store.

### D-106 "Make room" uses a spare address in the other bench network (2026-11-26)
Bench: B's "Make room" step on switch A ended "The switch took the command but does not
answer at 192.168.1.3". The SSH driver did not recognise the 2930F's refusal wording ("An
interface with the same IP address or subnet or an overlapping network … already exists",
seen on the console on 2026-11-25, D-103), so it took a refusal for acceptance. The step
recorded no device output, so the refusal is inferred, not seen; A was left at 192.168.1.1.
- The wording is now a rejection in the ArubaOS-Switch SSH driver. A move refused before any
  change ends **Failed: nothing was changed**, not Needs attention.
- The spare address is **192.0.2.3** (same mask as A's own), in the PC's other bench
  network, so it is not a second address in A's network. Unverified: whether the 2930F takes
  an address of another network next to its own; a refusal stops the step with nothing
  changed. Q-45 updated.

### D-107 "Make room" switches off the first switch's management port, unsaved (2026-11-26)
Bench (bench log, 08:08): with the spare address 192.0.2.3 (D-106), switch A accepted the
address, but SSH to it from the PC (source 192.0.2.50) went unanswered. A's team file allows
management only from 192.168.1.0/24 (`ip authorized-managers`,
`vendor-support/aruba-2930f-staging.md`), and the switch refuses a second address in that
network. So no spare address can work on a staged 2930F. D-096 and D-106's spare address
is withdrawn.
- **Product owner's choice:** UNDM switches off A's management port, unsaved, with
  `interface <port> disable` at configuration level. This is the vendor's ArubaOS-Switch
  CLI as quoted from the Management and Configuration Guide; it has not been run on this
  bench yet, so the step stays experimental. Never `write memory`.
- **Which port:** the one untagged port of the VLAN holding A's address, from A's running
  configuration. Several ports are refused; UNDM cannot tell which one the PC uses.
- **Evidence:** the session ends with the port (expected), then A's address must stop
  answering within 30 s (D-031). If it keeps answering, or the switch rejects the command
  ("invalid port" now recognised, as seen on the console on 2026-11-25), the step ends
  Failed with "nothing was changed on it".
- **After:** the device note `management_port_off` (port, since) replaces
  `temporary_address`. The run board and the device page say "Port 2 off until its next
  power-on". The note clears itself when A answers again, or by hand.
- **Recovery:** switch A off and on. Nothing was saved on it, and its file and password
  stay.
- The timed variant asked for on 2026-11-25 (port back after ~30 minutes) still has no
  verified command; A stays off the network until it is switched off and on.
- **Bench, 2026-11-26 08:27 (first run):** worked. The session stayed open and silent after
  the command, so UNDM waited out its read timeout (2 minutes) before checking; since v80 that
  read waits 10 s. B's file then loaded at 192.168.1.1.

### D-108 A real finish to staging a system (2026-11-26)
Product owner, after the first system staged end to end through the wizard (Make room
included): "I still do not see the whole process being finished or completed". The Report
step said "All 4 devices are staged" in prose; the stepper stayed open and nothing recorded
the end.
- **Finish checklist** on the Report step. Ticked by UNDM:
  - every device's latest staging plan succeeded;
  - no switch left with its port off (D-107), with a Test button after switching it off and
    on;
  - safety switches off, with **Turn them off** (the audited policy change).

  Ticked by the person (kept per system in the browser):
  - the FortiGate license loaded or not needed;
  - report saved (Print / Save as HTML tick it);
  - backups downloaded (the download ticks it);
  - devices powered off and labelled.
- **Finish staging** is enabled when all are ticked. The server checks again: the named
  devices' latest staging plans succeeded and none has its port off. It records
  `Project.staged_at` / `staged_by` (migration 1e637569cbdd) and audits `system.staged`.
- **Shown everywhere:** the stepper shows every step done ("finished <date>"); the report
  says when and by whom; the Systems list, the system page and Home show **Staged <date>**.
- **Reopen** by hand (`system.reopened`), or automatically when a new staging plan is made
  on the system, so a finished system never hides newer work.
- **Amended, bench 2026-11-26 (v81):**
  - A switch whose port Make room switched off is not tested: switched on again it answers
    at the address the other switch now has, so a test could reach the wrong switch. The
    person states it was switched off and on (**It was switched off and on**, audited
    `device.management_port_on`); a later plan or read that reaches it also clears it.
  - Safety switches fixed in `backend\.env` are named with their exact lines, in the
    checklist and in Settings → Safety: deleting them once hands the switches to Settings.

### D-109 The FortiGate license is an optional last step of its staging plan (2026-11-26)
Product owner: the license could not be found in the app (it was only in the FortiGate's menu,
⋯ → Load license…, D-100), and loading it must be optional because the file is often not
there when the firewall is staged.
- **Wizard step 2:** the FortiGate card has **License file (optional)**. Choosing a file
  stores it for the device (never shown, as D-100) and adds a `license` step as the last step
  of its staging plan, previewed at its run like the other later steps. Without a file the
  plan has no such step, and nothing is missing.
- **Later, also after staging:** the device menu's **Load license…** (an approved plan of its
  own), unchanged.
- **Finish checklist:** ticked by UNDM when the plan's license step succeeded; otherwise
  "loaded, or later", ticked by the person, with where to load it later.
- Still experimental: the license load has not run on a FortiGate yet (Q-46).

### D-110 Black Box LIG1014A: both image banks get the approved version (2026-11-26)
Product owner: as on the 2930F, both image banks of the LIG1014A must hold the approved
release. Bench (web page "Software Image Selection", 2026-11-26): after UNDM's upgrade the
active image is v00.01.01 and the alternate keeps v00.01.00. So `firmware upgrade` writes the
bank that is not running and starts from it (as also seen on 2026-11-24).
- **"Also write it into the backup slot":** for the LIG1014A this runs the same `firmware
  upgrade` a second time. It fills the other bank, and the switch restarts from it. UNDM
  waits for it, then requires both banks (`show version`: Active and Alternate Image) to
  show the version, or the step fails.
- No `firmware swap` or `reload` is used.
- Experimental until run on hardware. A switch already at the version (this bench's unit)
  gets only the second upgrade.
- The wizard ticks the option by default when an image is chosen for a switch that has a
  second bank (2930F, LIG1014A); it can be unticked.

### D-111 Generating a system's files from the team's templates by zone (2026-11-26)
Product owner: UNDM should generate the files of all four devices of a system; the FortiGate
base file stays the same for every zone. The product owner supplied the current files of
two zones.
- **The team's numbering convention.** Five rules turn every file of one zone into the
  other zone's file exactly (all four files, every line):
  1. the zone tag `z` + 3 digits;
  2. `10.(127+zone).x.x`;
  3. `10.zone.x.x`;
  4. `10.0.zone.x`;
  5. `130.zone.x.x`.

  Everything else is copied unchanged. Zones run from 1 to 128 (127+zone ≤ 255). These are
  the team's convention as shown by its files, not vendor facts; a new file version is
  checked again on import.
- **Templates stay outside the code.** They are kept in UNDM's database on the PC
  (`config_templates`, migration bc4f1515c70a), imported in Settings → For all systems →
  Configuration templates, one per role:
  - FortiGate base (used as it is);
  - FortiGate site script;
  - BH-DMZ 2930F;
  - LTE 2930F;
  - Tetra Black Box.

  The team's files are never committed; tests use fictional zones.
- **Import.** The reference zone comes from the file name, or is given. UNDM counts the
  replacements per rule and lists lines that still hold the zone's number in another form,
  for a person to check. With the same file for a second zone, the template is kept only
  if it gives that file exactly (`verified_zone`). A newer version becomes current; older
  ones are kept.
- **A system's zone.** `Project.zone`, set in Stage a system step 1 and prefilled from a
  `zNNN` in the system name.
- **Generate** (wizard step 2): renders each role's template for the zone and stores it on
  its device as an imported file named as the team names it. Every existing check applies:
  recognition, the secret slot, the HTTPS-certificate requirement, naming from the hostname.
  The wizard's choices are filled.
- **Compare with the devices' files** (read-only): each rendered file against the best
  matching file a person imported on that device, line by line, with the first differences.
- Generated files reach devices only through approved plans, as before.
- Audited: `template.import`, `template.delete`, `config.generate` (versions, zone, hashes;
  never content).
- **Local check (2026-11-26, not committed):** the four files of the first zone supplied,
  imported with the second zone's files as proof, all verified. Generating for the second
  zone through the API gave its files identical line for line.
- **Byte for byte (v83, product owner decision 2026-11-26).** The product owner compared
  UNDM's files for a third zone with the team's own: all four were identical line for line, and the
  Black Box file byte for byte. Three of the team's files are written with Windows line
  endings (CRLF) and no line break after the last line. UNDM had written LF with a final
  line break. Decision: generated files must match byte for byte.
  - A template keeps the imported file's formatting (`line_ending` lf|crlf, the one most
    lines use; `final_newline`), detected from the file as supplied, before UNDM normalises
    it (migration e1c8964a4d52; existing templates default to LF with a final line break,
    so re-import them once).
  - `configgen.zone.as_file` writes a normalised text in that formatting; only line endings
    change. Downloads use it: `GET /api/templates/{role}/file?zone=N` and
    `GET /api/templates/files.zip?zone=N` (every current template, the team's file names;
    audited `template.files_export`, names only). The wizard's step 2 has **Download the
    files for zone N**; Settings has a download per template for a chosen zone.
  - Files stored on devices for plans stay normalised, as every imported file is: the
    drivers send them line by line, so the devices get the same lines either way.
    **Compare** stays line by line and says that line endings are not compared.
  - An import with a second zone's file also reports whether the download is that file byte
    for byte (`verified_bytes`).
  - Local check (not committed): the first zone's files imported with the second zone's as
    proof (all four byte for byte); the third zone's zip compared with `cmp` against the
    product owner's files for that zone: all four identical byte for byte.

### D-112 Nokia 7705 SAR-Hmc: first access over the console (2026-11-26)
Product owner: every system also has a Nokia modem (7705 SAR-Hmc) and a Nokia Flexi BBU.
The modem is staged over its console cable only. A factory unit refuses the default login;
the team "breaks" it with a boot-menu procedure, recorded on the console and supplied.
- **Evidence.** The recording (TiMOS 20.5.R1) and Nokia's public guides, quoted in
  `docs/vendor-support/nokia-7705-sar-hmc.md`. Every question UNDM answers and every command
  it sends is in the recording, except `environment no more` and the pager text, which Nokia
  documents. The default login `admin`/`admin` is Nokia's documented default and is what
  the team types after the boot-menu steps (product owner).
- **Where it runs.** Console setup. It is a console bootstrap of a factory-default device,
  so it falls under the existing exception to the deployment lifecycle (D-025) and keeps its
  safeguards: preview, typed device name, the real-device switch, a factory check, read-back
  before saving, audit. No new exception was added.
- **Procedure** (`provisioning/sros_sar.py`): the person presses Run and switches the modem
  off and on. UNDM reads the boot options the modem lists, sends a key only to a factory
  unit (one with `auto-discover` lines), answers the recorded boot-menu questions in the
  recorded order (configuration file `none`, auto-discovery `no`, boot options file not
  written), logs in with the factory login, then: `admin save config.cfg`,
  `exec cf3:/config.cfg`, the admin password, `bof primary-config`, `bof persist on`,
  `show bof` read back, `bof save`, `admin save`, `show system information`.
- **Answering only what is known (D-031).** Any other question ends the run with the modem's
  words; a line starting `MINOR:`, `MAJOR:`, `CRITICAL:` or `Error:` ends it; `bof save`,
  `admin save` and `exec` must show their recorded confirmations.
- **The password** is the device's login in UNDM (user name `admin`). It is typed on a
  command line the modem echoes, so the console session masks listed secrets in both
  directions (`ConsoleSession.secrets`); it never reaches the transcript, a message or the
  audit. A password with spaces, quotation marks or non-ASCII characters is refused before
  anything is sent.
- **A unit that is not from the factory** (no `auto-discover` in its boot options) is left
  alone: no key is sent. If it accepts the device's login the run ends "already done".
  Resetting a staged modem is not offered; it would replace its configuration and needs
  its own decision, as D-057 was for the 2930F.
- **Model and drivers.** Catalog entry `nokia-7705-sar-hmc` (router); `mock.nokia.sar`
  (simulated) and `console.nokia.sar` (experimental, console only: every operation of the
  driver contract is unsupported for now). A device reached over its console only needs no
  management address; network tests say so.
- **Wizard.** A fifth role, staged over its console only: no plan yet. It counts as staged
  after its first access, in the report and in Finish staging (`finish_system`).
- **Not built:** loading the modem's configuration (next: a plan over the console), its
  file by zone, facts, backup, firmware. Open questions Q-49 to Q-53.
- **Status:** experimental. Run only on the simulated console; the first bench run decides
  the rest.
- **First bench run (2026-11-26, v84): the question was never answered.** UNDM received the
  whole start of a factory unit (U-Boot, Linux, the TiMOS boot ROM, the boot loader), the
  boot options and the 3-second question, printed again each second as it counts down. It
  pressed no key; the unit started normally and UNDM gave up after its 4-minute limit with
  "start-up text did not appear". Nothing was changed. Causes, all UNDM's:
  - questions were matched only at the very end of the output, after a pause. A control
    character after the sentence (backspaces to redraw the countdown, say) or a steady
    trickle of bytes kept that from ever happening. Reproduced with the real session
    settings; the cleaned transcript cannot show which one the unit does;
  - the unit reaches the question about 2.5 minutes after power-on (its own clock lines),
    which left under 90 seconds to switch it off and on;
  - the message said nothing had appeared although text had.
- **Fix (v85):**
  - questions with a time limit, and the login prompts, are found anywhere in the output and
    answered at once (`ConsoleSession.wait_for`); command-line prompts still wait for the
    answer to end;
  - control characters other than line feed and tab are dropped from the text and counted;
    a matched prompt never waits past its deadline;
  - the key is **Enter**, as the team presses (product owner, 2026-11-26; closes Q-49);
  - UNDM waits up to 10 minutes for the question;
  - messages tell "nothing arrived" from "text arrived but no question" and from "not
    recognised";
  - the raw characters at the question (control characters written out) and the counts of
    dropped ones are returned as technical details, masked, added to the sanitized
    transcript and the audit: the next bench run shows exactly how the unit writes it
    (Q-55);
  - while it runs, Console setup shows the stage, the time, the bytes received and the last
    line (`GET /api/devices/{id}/provisioning/console-progress`, in memory, read-only);
  - shared text also masks UUIDs (the unit's flash volume UUID appears in its start).
- The steps after the question (boot menu, login, commands) have still not run on a modem.
- **Second bench run (2026-11-26, v85).** Enter at the 3-second question worked and the
  modem opened its boot menu. UNDM then stopped at "Type "sros" and hit ENTER within 30
  seconds…", reporting it as a second, unexpected question. Nothing was written.

  The technical details showed the raw characters:
  - the 3-second question: `\r` + sentence + three spaces + three backspaces;
  - the sros question: a one-line field. It is `\r` + question + a space + what has been
    typed + five spaces + five backspaces, **redrawn whole on every key** (and, by its
    countdown text, each second). UNDM saw the redraw after its first letter as a new
    question.

  The countdown starts at 30 seconds; the recording's "25" was the count when the person
  typed. Line endings are `\r\r\n`.
- **Fix (v86):**
  - a question already answered that appears again **on the same line** is a redraw and is
    ignored. After a line break it is the question asked again: UNDM stops and answers
    nothing twice;
  - typed answers go one key at a time (0.15 s apart, as a person types);
  - Enter is pressed only once the modem shows the answer, in its redrawn field or as a
    plain echo. Otherwise UNDM stops without Enter;
  - each boot-menu step may take 40 s (longer than the 30-second countdown);
  - the raw characters at every boot-menu question are kept as technical details (Q-56).
- **Third bench run (2026-11-26, v86): the first access worked on hardware**, from the
  3-second question to "Changes Since Last Save: No". The other boot-menu questions echo
  plainly (Q-56); `admin save config.cfg` confirms with "OK" and "Completed." (Q-52).
- **v87:**
  - UNDM ends with `logout` and checks that the login prompt appears. Nokia documents this:
    "When the logout command is issued from the console, the login prompt is displayed"
    (Q-51). The console is no longer left logged in as admin;
  - `admin save config.cfg` must confirm;
  - shared text masks SNMP engine IDs (their tail is a MAC address of the unit; one was left
    unmasked in this run's shared transcript);
  - the transcript marks a typed password as "(password: not shown)". The sharing filter had
    garbled "(password sent)" into "(password ***REDACTED***".

### D-113 Nokia Flexi BBU (FSMF): guided by hand first (2026-11-26)
Product owner: the BBU is an FSMF staged in the browser through WebEM on the LMP port
(192.168.255.129): firmware first, then the SCF. The team has no Nokia tool for scripted
operations.
- A web search found no public description of an interface to WebEM. A copy of Nokia's
  WebEM User Guide says its interface is binary and not for third parties, and names a
  "WebEM Remote Tool" for automation whose commands are not public. Everything found is
  unverified (`docs/vendor-support/nokia-flexi-bbu.md`).
- **Decision:** UNDM does not drive the portal. The first version keeps the firmware package
  and SCF with the system, makes the SCF by zone if two zones' files prove the rules, checks
  read-only that the LMP answers, opens the portal, shows the steps and records who did
  what. Automation waits for Nokia's tool with its manual, or for a later decision on
  browser automation after bench screenshots.
- Not built yet; needs the answers to Q-54.

### D-114 The modem's file and the Flexi BBU's SCF from templates, by zone and system (2026-11-26)
The product owner supplied, for two systems in two zones, the LTE modem's configuration
file and the Flexi BBU's site configuration file (SCF, RAML XML), plus the team's PCI table
(a workbook). Their decisions, the same day:
- the cells' PCIs come from the PCI table's **Compact Sector** columns (cell 1, cell 2),
  never from the supplied file;
- latitude, longitude, altitude and the cells' root sequence index stay as in the template;
- the SCF's `descriptiveName` follows the pattern `<site type>-<system>-Z<zone> …`, even
  though one supplied file has a free-text label there;
- the modem's admin password is not kept in a template; a handed-out file takes it from the
  modem's login;
- a generated SCF's name ends with the time it was made;
- B systems (two cells) only, for now.

**Rules** (`configgen/zone.py`), applied only to the roles `modem` and `bbu_scf`, beyond
D-111's five:
1. `Z`/`Zone` + the zone in 3 digits;
2. `tac` = the zone;
3. `MRBTS-<n>`, and the system letter + 3 digits, alone or after a site-type prefix, with or
   without a dash. Never inside a number or before a hex digit, so certificate and serial
   values are left alone;
4. `phyCellId` of `LNCEL-<k>` = the table's PCI for cell k;
5. the modem's `password "…"` becomes a secret slot.

The modem file's name keeps its zone tag without leading zeros (`…z<zone>.txt`), as the
team names it.

**Proof (local, not committed).** The first system's files, made into templates and
rendered for the second system and zone:
- the modem file came out byte for byte identical;
- the SCF came out identical except three lines, each from a decision above: the two
  `phyCellId` values (now from the table) and `descriptiveName` (now the pattern).

**System.** `Project.system_id` (e.g. B007), prefilled from the system name and set in
wizard step 1 with the zone (migration 96bf3e258ce6). Templates record their reference
and checked systems.

**PCI table.** Settings → For all systems → PCI table:
- imported from .xlsx (read with the standard library; no new dependency) or CSV;
- kept in `app_settings`; audited without its rows;
- PCIs must be 0–503 (3GPP TS 36.211).

**Downloads:**
- `POST /api/projects/{id}/files.zip` gives a system's files for its zone and system. The
  modem's file gets the password of the modem device's login and is left out, with the
  reason, when there is none.
- Settings downloads never include the modem's file.
- What was left out travels in `X-UNDM-Skipped`.
- Generated files stored on the modem device keep the password slot, for the console load
  still to be built.

**Import check.** A second file that differs is shown line by line. The person may keep
the template anyway: "Keep it anyway", `accept_differences`, recorded as
`counts.accepted_differences`, audited with line numbers only.


**Amendment (2026-11-26, v89): reading a team file's zone and system.** Bench: the import
dialog left the zone empty for the modem file `LTEModem…z<zone>.txt` (written without
leading zeros), and the system empty for an SCF whose name holds both `MRBTS-<n>` and the
eNodeB's `eNB1`.
- File names: the zone is `z`/`Zone` + 1 to 3 digits (`zone_from_name`). A file's text
  keeps the strict three digits (`zone_from_text`): there a short `z1` could be anything.
- System in a name: the letter + 3 digits or `MRBTS-<n>`, either case; a shorter `B7` only
  when the name has neither, and never after `eN` (eNodeB).
- The dialog reads the name first and the file's text when the name says nothing. It says
  where each value came from, keeps what the person typed, and points out a name and text
  that name different zones or systems.

**Amendment (2026-11-26, v89): a team file's own `${…}`.** The team's FortiGate base file
was refused because it contains `${hostname}`, `${vdom}` and the like: FortiOS's own report
layout variables. Only UNDM's own markers (`${zone}`, `${sys}`, `${pci_1}`, …) are refused
now. Any other `${…}` is the file's text: rendering touches only UNDM's markers, so it
reaches the device unchanged. Checked locally on the team's base file: imported, and
downloaded byte for byte.

### D-115 The systems' own logins become logins for all systems (2026-11-26)
**Request (product owner):** bring all logins of the existing systems into Settings → For
all systems, so every system can use them, under clearer names. D-105 had left existing
systems' logins where they were.

**Decision.** Settings → For all systems shows **Logins made in the systems** while any
system has logins of its own. **Bring them here…** first shows what will happen, then does it
in one step (audited, `credential_ref.share_all`):
- A login keeps its id, its password in the Credential Manager, and the devices and plans
  that use it. Only its owner (and its name) changes.
- Logins with the same user name and password are one login. The oldest is kept, or the
  login for all systems that already has them. The others' devices and plans (login after
  loading, file secrets) move to it, and they are removed with their stored password. The
  wizard's choices kept in the browser follow.
- Passwords are compared in memory only. A login without a stored password is never merged.
- Suggested names, editable before confirming:
  - the manufacturer and model of the devices that use the login (two at most, else "All
    devices"), then its user name: "Aruba 2930F – manager";
  - "(no password)" for a login without a password;
  - "tunnel key" for a FortiGate site file's pre-shared key;
  - two suggestions that would clash get the old name in brackets;
  - a login nothing uses keeps its name.
- Names are unique among the logins for all systems (case ignored).
- Refused while a plan is running, so no run loses its login in the middle.
- A system can still add a login of its own for a device that differs (D-105).

### D-116 The modem's configuration file is loaded over its console by a plan (2026-11-26)
**Request (product owner):** after the first access (D-112), load the modem's file, generated
from its template (D-114), instead of pasting it on the console by hand.

**Decision.** The load is an ordinary plan (preview, approval, the real-device switch,
audit): the lifecycle rule is kept, and no new exception is made. The wizard's modem gets a
second step, "Its configuration file (console)", after its first access. Driver
`console.nokia.sar` (experimental):
- **Its port.** Devices gain a declared `console_port` (the PC's serial port, migration
  6532b887f06e):
  - the first access saves the port it used; Edit on the device page changes it;
  - Console setup and plans share one lock per port, so a port is used by one session at a
    time.
- **The session.**
  - Enter wakes the console. If someone is still logged in, UNDM logs out first.
  - UNDM logs in with the device's login, then sends `environment no more`; at the end,
    `logout`.
  - Making the plan logs in and reads the configuration; nothing is changed.
- **Reads.**
  - `show system information` (bench) gives the facts.
  - `admin display-config` gives the running configuration, before and after. Nokia's 7705
    SAR Basic System Configuration Guide documents `admin display-config [detail | index]`
    (read through a web search result on 2026-11-26: documentation.nokia.com cannot be
    reached from the development environment). The team's file is this command's output.
- **The load.**
  - UNDM sends the file's configuration lines as written, one at a time, and waits for the
    prompt after each.
  - A line answered with `MINOR:`, `MAJOR:`, `CRITICAL:` or `Error:` stops the load. The
    message names the file line, quotes the modem's words, and says nothing was saved.
  - Comment lines, blank lines, `echo` lines (they only print a heading) and `admin save`
    are not sent. That is UNDM's choice; they configure nothing.
- **The password.**
  - The template's password slot is filled from the modem's login when the line is sent.
  - A file that writes a password of its own is loaded only if it is the login's password.
  - The password is masked in the transcript in both directions.
- **Saving.** Once every line is accepted, `admin save` must answer "Completed."
- **Verification (D-031).**
  - UNDM logs out and logs in again with the modem's login.
  - `show system information` must then show the file's system name and "Changes Since Last
    Save: No".
- **Recovery.** A load that stops before `admin save` leaves the saved configuration
  untouched. The plan says so ("switched off and on, the modem starts with its saved
  configuration"), through a new driver hook `manual_recovery`.
- **Finish staging.** It now needs the modem's file plan to have succeeded, not only its
  first access.

**Proof (local, not committed).** The team's two real modem files were made into templates
(the password as the slot) and loaded on the simulated console:
- 149 lines were sent from each file: 32 comment lines, 12 blank lines, 13 echo lines and
  one `admin save` were left out;
- the system name was verified;
- all 90 checkable lines were present afterwards.

The simulated unit accepts any line (SYNTHETIC); how a real modem takes each line is Q-58.

**Amendment (2026-11-26, v91): a modem first accessed before v90.** Bench: making the
modem's plan answered "say which serial port of this PC it is on". The unit had its first
access under v87, before the port was saved. When a console-only device has no port, UNDM now
takes the port of its last successful first access, as audited then. It is the port the
person chose; UNDM saves it on the device and audits it (`device.console_port_set`). Without
one, the message says where to set it (Edit on the device page, Console port).

**Amendment (2026-11-26, v92): the first bench run of the load passed.** Real 7705 SAR-Hmc
(TiMOS 20.5.R1), after its first access, with its generated file:
- making the plan logged in over the console and read `admin display-config`;
- the run sent 149 configuration lines one at a time in about one minute, and every one was
  accepted (no `MINOR:`/`MAJOR:`/`CRITICAL:`/`Error:` line);
- `admin save` was confirmed;
- the new login worked when UNDM logged in again, the system name was the file's, and
  nothing was unsaved.

Q-58 is answered. The save now has its own event in the plan ("saved ('admin save':
Completed.)"); before, it was folded into the "line(s) accepted" line.

### D-118 Open a console window on a console-only device (2026-11-26)
**Request (product owner, bench):** the device menu should open the modem through its
console, as it opens an SSH window for the others (D-098).

**Decision.** Devices reached over their console only (the modem) get **Open console window**
instead of Open SSH window. "Wait until it answers" is hidden for them (they have no network
address), and Console setup is offered.
- **The terminal.** UNDM starts a terminal on the PC, on the device's saved console port, at
  the speed its driver declares (115200 for the 7705 SAR-Hmc):
  - PuTTY when it is installed: `putty -serial COMx -sercfg 115200,8,n,1,N`, the options of
    PuTTY's manual;
  - otherwise pySerial's own terminal, which is installed with UNDM:
    `python -m serial.tools.miniterm COMx 115200`; Ctrl+] closes it.
- **UNDM types nothing into it.** What is done there is outside UNDM's plans and audit, as with
  the SSH window. Opening the window is audited (`device.session_opened`, program and port).
- **Refused:**
  - while UNDM itself uses the port (Console setup or a plan);
  - for simulated devices;
  - from another PC than the one running UNDM.
- **A shared port.** A Windows serial port has one user at a time. While the window is open,
  UNDM's own use of the port fails with its "could not open" message; close the window first.

### D-117 The Flexi BBU in the wizard: guided steps, recorded (2026-11-26)
**Request (product owner):** the BBU as a wizard device. Its staging is done in its web portal
(WebEM) by hand first; automation comes after a first run done together (D-113).

**Decision.** The wizard gets the role **Nokia Flexi BBU (FSMF)** (driver
`guided.nokia.flexi`, simulated twin `mock.nokia.flexi`). Its address is 192.168.255.129 on
its LMP port, checked on port 443.
- **What UNDM does and doesn't do.**
  - UNDM never logs in to the BBU and changes nothing on it, so it has no login in UNDM, no
    plan, and no real-device switch applies.
  - Its only check is read-only: something answers on port 443 at its address.
  - New capability `supports_guided_staging`; the driver contract test now says such drivers
    refuse configuration changes.
- **Choices in step 2.**
  - The approved software package from the Firmware page, uploaded with its SHA-256 (new
    platform "Nokia Flexi BBU (SBTS)").
  - The SCF, made by **Generate** for the system's zone and system, with the cells' PCIs from
    the PCI table (D-114).
- **The steps (step 4).** The BBU's card shows **Open its portal** and four steps, in order:
  1. **Its portal answers.** UNDM checks.
  2. **Software package loaded and in use.**
     - The card shows the file name, version and SHA-256, and offers a download from UNDM.
     - The person notes where in the portal and the version shown.
  3. **SCF loaded and in use.**
     - The card offers the SCF byte for byte as the team writes it (the template's line
       endings).
     - The person notes where in the portal and what it reported.
  4. **Its state checked.** The person notes what the portal shows.

  Each step records who and when, the note, and the file's name and SHA-256 (table
  `guided_steps`, migration 4dbe2fd28d85; audited `guided.step_done`).
  **Undo** clears a step and the ones after it (`guided.step_undone`).
- **Where in the portal.** UNDM's steps do not say where in the portal each step is done: no
  Nokia document is available. The notes of the first run done together record it (Q-54), and
  that is what any automation will be built from.
- **Finish staging and the report.** The BBU counts as staged when all four steps are
  recorded. The report lists the steps with who, when, the notes and the files' SHA-256.
- **Downloads.**
  - The firmware repository serves a stored package (`GET /api/firmware/images/{id}/file`),
    so the person loads exactly the approved file.
  - The guided step serves the SCF (`GET /api/devices/{id}/guided-file/{version}`).

### D-119 One design system, checked for WCAG 2.2 AA (2026-11-26)

**Request (product owner):** every page and workflow refined to industry standards; "make it
always simple to use … keep pages and interfaces very clean and professional". A neutral
enterprise look, light mode with an optional dark mode, accessible to WCAG 2.2 AA.

**Decision.**
- **Theme** (`frontend/src/theme.ts`, `AppProviders.tsx`): Mantine with the Windows system font
  (no font package), headings by level (h1 26 px … h4 15 px), primary blue at shade 8, and
  colour tokens for light and dark chosen so that text reaches 4.5:1 and controls 3:1. The
  colour scheme is remembered in this browser (`undm.color-scheme`); light by default.
- **Building blocks**: `Notice` announces errors as alerts, running status politely, cautions
  in place (WCAG 4.1.3); confirmations start on Cancel and give focus back to the button that
  opened them; every page names the browser tab (2.4.2) and moves focus to its title after
  navigation (2.4.3); a skip link and scroll padding keep focus visible (2.4.11); `DataTable`
  shows loading, error, empty and rows in that order, named for screen readers; `ReasonButton`
  says why a button is disabled; `Tag` colours mean something (info, success, warning,
  danger, neutral, simulated).
- **One word for each thing** (`services/labels.ts`): plan stages Check and preview → Approve →
  Device check → Back up → Change → Verify → Done; step names; "Make room".
- **Checks that keep it so**:
  - `tests/theme.test.ts` computes the contrast of every token in light and dark;
  - `tests/conventions.test.ts` counts what is left to clean (coloured text, hand-picked badge
    colours, heading sizes, unnamed tables, written-out routes, synonyms, "Back" in dialogs);
    each budget may only go down, and the number of "experimental" labels may not;
  - `e2e/a11y.spec.ts` runs axe (WCAG 2.0–2.2 A and AA) on every page in light and dark, and
    `e2e/layout.spec.ts` checks that no page scrolls sideways at 1366 and 390 px.
- `@axe-core/playwright` is a dev dependency for those tests only.

### D-120 Navigation in three groups, one place for every address (2026-11-26)

**Found:** a flat sidebar of eight entries plus Advanced; four addresses that differed from
their labels (`/projects` for Systems, `/deployments` for Plans, `/provisioning` for Console
setup, `/configurations` for Files); a staging plan lit up "Stage a system"; no page for an
unknown address; Files and Console setup were top-level entries although each is a tool for
one device.

**Decision.**
- **Sidebar** (`components/nav.ts`): **Work** (Home, Stage a system, Systems), **Setup**
  (Firmware, Settings) and **Advanced** (Devices of all systems, Plans, Console tool,
  Topology, Audit log). Advanced is a real button (`aria-expanded`), folded until opened or
  while one of its pages is shown. An entry is active on its page and the pages below it,
  never on a page that only starts with the same letters; a device page belongs to Systems.
- **Addresses** (`src/paths.ts`): `/systems[/:id]`, `/plans`, `/plans/new`, `/plans/:id`,
  `/plans/staging/:id`, `/console`. Every link is built there; the conventions test allows
  none written out elsewhere. The old addresses redirect with their query string
  (`/projects`, `/deployments[?project=…]` → `/plans/new?system=…`, `/staging/:id`,
  `/provisioning`, `/configurations?device=&version=` → the device's Files tab), so bookmarks
  and links in old bench logs still work. An unknown address shows **Page not found**.
- **Files** is the device page's tab (`?tab=files`, the old `configs` still opens it); the
  separate Files page is removed. The Intent tab is called **Intended settings**.
- **System page tabs** follow the address (`?tab=devices|plans|logins|settings`).
- **Breadcrumbs** on the device, plan and staging plan pages: Systems › the system.
- **Settings tabs**: Logins (logins for all systems, bringing in the systems' own logins,
  default logins per device), Templates (templates and the PCI table), Certificate, Safety,
  Your name and appearance, About (version; for engineers: device models, drivers, API
  documentation). The old tab names open the tab that now holds their content.
- **Header**: "Acting as <name>" links to Your name; the database-upgrade notice says what to
  do in plain words, with the exact command and a Copy button under More.
- **Stage a system remembers** where the person was (`undm.wizard.last`,
  `undm.wizard.<system>`: step and Real/Practice). `/stage` goes back to the last unfinished
  system at its step; `/stage?choose=1` (and "Stage another system") shows the chooser. The
  prefix is not `undm.stage.`, which holds the wizard's file and login choices.


### D-121 Stage a system: fewer clicks, nothing left half-saved (2026-11-26)

**Found:** the zone and system looked filled in but were saved only with a button; each device
was added with its own button; the only approved image was never chosen; the 2930F's test
failed before its console setup; the console setup left the wizard with no way back; a switch
that was off could only be turned on in Settings; logins were chosen in eight places with
five different directions to where logins live.

**Decision (steps 1 to 3).**
- **Step 1.** The zone and system save by themselves a moment after typing ("Saving…",
  "Saved"), and whatever is still pending is saved when the person leaves step 1.
  **Add all missing devices** adds every role without a device, with exactly what each card's
  "Add it" adds (`deviceInputFor`: catalog model, bench address, the role, the default login
  of a real device). Real or Practice is remembered per system (D-120).
- **One login picker** (`features/logins/LoginSelect`): logins for all systems first, then the
  system's own; a login without a stored password says so; with no logins at all it links to
  Settings → Logins. Used in step 1, step 2 (login after loading) and the console forms.
- **Step 2.** The only approved image that fits a real device is chosen once, like the default
  logins: a choice the person cleared stays cleared. "No approved image" links to the Firmware
  page.
- **Step 3.** **Test all** tests every device that can be tested now, one after the other in
  the order of the roles. A real device whose console work is not done (the 2930F's console
  setup, the modem's first access) says it waits for it instead of offering a test that can
  only fail.
- **Console setup inside the wizard** (`?step=n&console=<device>`): the 2930F's console setup
  and the modem's first access open below the stepper, with **Back to <step>** above the form
  and after a successful run; the browser's Back works too. The forms are the console tool's
  (`ConsoleSetup`, `ArubaBootstrap`, `ModemFirstAccess`), so the typed device name, preview,
  factory check, read-back and audit (D-025) are unchanged.
- **Safety switches in place.** Next to an action on a real device, the safety line offers
  **Turn real-device changes on…** (then firmware changes) with the same dialog, tick box and
  audited change as Settings → Safety (`useSafetySwitch`). A switch fixed in the start-up file
  is still changed only there. The default stays off.

**Decision (steps 4 and 5, approval everywhere).**
- **Check and run.** Each device card has one primary action. **Check and run…** makes the
  plan (the check reads the files, the image and the device and changes nothing), shows its
  steps, and one confirmation, **Approve and run**, approves and starts it. If the check finds
  a problem, nothing is approved and the dialog says why. A plan already waiting offers
  **Approve and run…** (or **Run…** once approved); a running plan offers **Stop**. "Make the
  plan only" and "Open the plan" stay in the card's menu.
- **Start all ready.** One dialog lists the devices that start now and those that wait, with
  the reason (`startOrder`, pure): a staged device or a running plan is left alone; console
  work comes first; switch B waits until switch A is staged (same final address); a last plan
  that did not succeed is not retried here; the BBU is staged by hand. After one
  confirmation each ready device gets its plan made (or the one waiting is used), approved
  and run, one request each, exactly as on its card.
- **After a failure** the card shows the step and its last error (`failureReason`), with
  **Open the step** (where a Needs attention step is marked as checked) and **Try again…**.
- **One approval dialog** (`ApproveRunBody`, `ApproveFields`) in the wizard, on the staging
  plan page and on the plan page: what will happen, the real device named, the safety switch
  with its in-place turn-on, the window (now −5 min to +8 h everywhere, at most 24 hours,
  `features/plans/window.ts`) and who approves. A button that cannot be pressed says why.
  Engineers keep separate Approve and Run on the plan and staging plan pages.
- **Staging alone** (product owner: "I am staging alone"): offered only when a firmware step
  waits, the person approving made the plan, and the rule "A second person approves firmware
  plans" is on and not fixed in the start-up file. Ticked, UNDM switches the rule off, approves,
  and switches it on again in all cases (`approveAlone`); each change is a `policy.change` in
  the audit log, and the server still applies the rule to every request. If it cannot be
  switched back on, the person is told, and the Finish checklist shows **Put it back on**:
  Finish staging needs the rule on (unless the start-up file fixes it).
- **Report.** Each device still to do links to its card in step 4 (`#device-<id>`).

### D-122 Device, system and plan pages: one main action, the rest under More (2026-11-26)

**Found:** the device page had Test connection twice, Retrieve information, Back up, Console
bootstrap, Edit and Delete as separate buttons; the system page header had six buttons; the
Plans page mixed four forms and the list of every plan; the plan page showed the raw apply
mode, and Cancel and Delete sat next to Approve and Run.

**Decision.**
- **Device page.** Header: environment and setup state as badges; **Test connection**
  (primary), **Edit**, and the device's own menu (⋯), which now also holds Edit and Delete
  next to console setup, restart, license, back up, files and log. The card "What the device
  reported" has one **Read information**. The login is changed where it is shown (the shared
  login picker).
- **Edit device.** Name, address, login (console port for the modem), site, rack, tags and
  notes first; connection details, environment, model, operating system and declared
  firmware under **Advanced settings** (opened by itself when the operating system does not
  match the driver).
- **System page.** **Stage this system** (primary) and **Add device**; bench log, backups and
  export under More. The devices are shown as a table, or as table and tree side by side
  (`undm.system.view`, remembered); the tick boxes and bulk actions are shared.
- **Plans.** The list has filters (system, type, and Waiting / Running / Needs attention /
  Finished) kept in the address, and **New plan**. **New plan** (`/plans/new`) holds the
  configuration-file plan; First login and Base-then-site (FortiGate, outside Stage a system)
  are folded under "More plan types"; firmware upgrades are planned on the Firmware page.
- **Plan page.** State and options as badges ("Backup slot too", "Older approved version
  allowed"); no raw apply mode; Approve or Run as the main action; **Cancel plan…** and
  **Delete…** under More.
- **Firmware.** **Upload image…** opens a dialog that starts from the device model; the
  platform follows from the model's real driver and the model is the first compatible one (a
  model UNDM cannot place still lets the person choose the platform). `?model=` (from Stage a
  system's "no approved image") opens it for that model. The checksum's explanation is under
  More; a missing field is named next to Upload.
- **Console tool** (Advanced): the same console forms as Stage a system; a device staged with
  the wizard links to its console work there.
- **Audit log.** Columns When, Who, What, On, Result. Every action the backend records has
  words (`AUDIT_ACTIONS`; a test reads the backend's source and fails on a missing one).
  Devices, systems and plans are named and linked; details are in words (yes/no, lists), with
  the action code and the recorded JSON under "Technical details". Filters: search, What,
  Result.
- **Topology.** Line colours from the theme; a link with a problem is also dashed, and the
  legend says so; issues show an icon and words; the node's environment uses the shared badge;
  every link in the list has an **Edit** button, so links can be edited from the keyboard; the
  side panel goes below the canvas under 1408 px.

### D-123 One word for each thing, and a checklist on Home (2026-11-26)

**Found:** several names for the same thing (system/project, plan/deployment/"Deploy",
login/credential, console setup/bootstrap, Retrieve/Check information, backup slot/secondary
flash, temporary address); plan and step names written out in five places; colours, badge
colours and heading sizes picked by hand page by page; "Getting started" on Home taught the
old manual flow.

**Decision.**
- **Glossary** (`services/labels.ts`): System, Device, Plan, Staging plan, Step, Login, File,
  Template, Firmware image; Complete file and Additions; Console setup (the modem: First
  access); Check and preview, Approve, Run, Stop, Test connection, Read information, Back up
  now; Backup slot; Make room. Dialogs close with Cancel (forms) or Close (read-only). The
  wizard's buttons say where they go ("Previous: Files and firmware", "Next: Run").
- **Checked on the source** (`tests/conventions.test.ts`), every rule now at 0: no colour-only
  text (warnings and errors are `InlineStatus` or `Notice`), no badge colour picked by hand
  (`Tag` tones), no heading size set by hand (the theme sizes headings by level: h1 26 px,
  h2 18 px, h3 16 px, h4 15 px), every table named for screen readers, no address written out
  of `paths.ts`, none of the old synonyms, no "Back" in a dialog. The number of
  "experimental" labels may not go down.
- **Home** (`features/home/SetupChecklist`): **Set up once** lists, from what UNDM already
  has, your name, logins for all systems (with their passwords stored), the default login per
  device (4), the templates (7), the PCI table, the certificate answers and an approved image
  for every model that gets firmware; each item not done has a button to the exact place. It
  folds to one line when all is done. **Continue staging <system>** returns to the unfinished
  system at its step; **Stage a system** is Home's one main action.

### D-124 The modem has a default login (2026-11-26)

The 7705 SAR-Hmc's first access sets the approved login (D-112), but Settings had no default
login for it, so every new system's modem started without one. `LoginDefaults` gains
`modem: {login}` (`services/app_settings.DEFAULT_FIELDS`); defaults stored before read back
with it empty. No migration: the defaults are one JSON value.

### D-125 After staging: a system is reached on the bench or in the network, through its BFW (2026-11-27)

Once a system is staged, its devices leave the bench switch and sit in the network on the
addresses their files gave them, all reached through the system's FortiGate 101F, the
**BFW** (the product owner's term), the central point of the architecture. The modem, for
instance, is then reached over SSH on its new address, not over its console cable.

**Decision (product owner, 2026-11-27).**
- **Through the BFW means this PC is on a BFW port.** The BFW routes it to each device's
  network address and UNDM connects straight to it. UNDM never changes the PC's network
  settings: when a route is missing it shows the Windows `route add` command to copy, marked
  as a suggestion.
- **A system is reached on the bench or in the network** (`projects.reached_via`, with its
  BFW in `projects.network_gateway_id`). Each device keeps its **bench address**
  (`management_address`) and gains its **network address** (`devices.network_address`),
  migration `9a1c5e7b3d20`.
- **One resolver.** `services/reach.reach_of` gives the address, port and driver of every
  connection; `build_driver` (the only place a `DeviceTarget` is made), the SSH window, the
  reachability check and the screens (`DeviceOut.connection`) use it. A driver may name the
  driver that reaches the same model in the network (`network_driver_id`; the modem's
  console driver names `ssh.nokia.sar`, D-127). `tests/test_reach_guard.py` lists every other
  read of a device address in the code, with its reason.
- **Changes stay on the bench.** Every way to make, approve or run a plan, console setup, the
  modem's first access and the guided steps are refused in the network; plans build their
  drivers for the bench. A verified load can therefore only ever move the bench address.
- **The network can be a live site.** Moving a system to the network marks its real devices
  **production**, so UNDM's own logins to them (Test connection, Read information, Back up
  now, ping and traceroute from a device, Check all from the BFW) need the start-up setting
  `UNDM_ALLOW_PRODUCTION_READ_ONLY` (the existing read gate). Ping and traceroute from this
  PC and the SSH and console windows stay available. Moving back to the bench marks them lab
  again. Both moves are refused while a plan runs, and audited
  (`system.reached_via_changed`).
- **Network addresses come from the files.** Readers per platform (`file_addresses`) give
  the addresses a file sets, with their line and the management limits the file sets:
  2930F VLAN addresses and `ip authorized-managers`; LIG1014A VLAN interfaces and `access
  management`; FortiOS interfaces with their VDOM and `allowaccess`, and the admins'
  `trusthost`; SR OS `interface` addresses. The LE2700A XML and the BBU's file have no
  reader. UNDM reads the files it last loaded, in step order (a FortiGate's base then site
  file), suggests one address only when the files leave no doubt (off the bench; allowing
  SSH; or in the BFW's networks), says whether this PC is inside the file's limits, and the
  person confirms it or types it (`device.network_address_set`, with the file and line).
  The readers were checked on the team's own files, locally and by counts only.
- **The simulated lab** keeps one unit per device at both addresses, so a practice system can
  move back and forth; the system package carries network addresses and console speeds, not
  where the system is reached (a copy starts on the bench).

**Not decided here.** Plans in the network: only after a bench run and after Q-62 (whether
the BFW translates addresses, which would break file transfers).

### D-126 A console window for every real device (2026-11-27, amends D-118)

For troubleshooting after staging, any device can be looked at over its console cable from
UNDM, not only the console-only modem. The window no longer depends on capabilities:
- the **COM port** is the one chosen, else the device's saved one, else the port of its last
  console setup or first access;
- the **speed** is the one chosen, else the device's saved one (`devices.console_speed`),
  else the one its model's driver documents, shown with its source, else the person chooses:
  2930F 9600 (the team's setting, bench); FortiGate 9600 (Fortinet's FortiOS CLI reference,
  `config system console`, default; not used on the bench yet, Q-60); LIG1014A 115200 8N1
  (Black Box's quick start guide; not used on the bench yet); 7705 SAR-Hmc 115200 (Nokia,
  bench).

What is chosen is saved on the device and audited (`device.console_port_set`), as are the
port and speed of a successful console setup or first access. The rest is as in D-118: PuTTY
(`-serial COMx -sercfg speed,8,n,1,N`) or pySerial's terminal, the port lock, from this PC
only, simulated devices refused, and UNDM types nothing.

### D-127 The modem in the network: read over SSH (2026-11-27)

Once its file is loaded the 7705 SAR-Hmc answers SSH on its network address (product owner;
not yet run from UNDM, Q-61). New driver `ssh.nokia.sar`, experimental, reads only: Netmiko's
`generic` type opens the session (in Netmiko 4.8 its terminal-server class, which sends
nothing at login; its `nokia_sros` type would send `//environment more false`, unverified on
this unit); the channel is used like the console and the bench-proven `SarConsole` sends
`environment no more`, `show system information`, `admin display-config` and `logout` (one
Enter only if no prompt shows up). Applying and saving are unsupported. A contract test checks
every declared network driver: same platform and simulated flag, SSH or a portal, no apply.

### D-128 Ping and traceroute for troubleshooting (2026-11-27)

From this PC, from the BFW and from any device whose driver has a documented command
(product owner, 2026-11-27), one address at a time:
- **The target** is one IPv4 unicast address chosen or typed by a person; never a name, a
  range or a network (`domain/troubleshoot.check_target`). Check all covers only the
  system's own addresses. Each request is audited (`troubleshoot.ping`,
  `troubleshoot.traceroute`, `troubleshoot.check_all`), the hops by device, for the
  topology's packet path to come.
- **From this PC**: Windows' own `ping -n N -w 1000` and `tracert -d -h 20 -w 1000` from
  System32 (Microsoft's Windows Commands reference), as an argument list, no shell, no
  window, a time limit; refused when UNDM does not run on Windows. A reply counts only from a
  line with `TTL=` from the target (ping exits 0 when a router says unreachable); hops are
  read from tokens that do not depend on the language (Q-64); the raw output is always kept.
- **From a device**, declared only with a vendor source, experimental, every command through
  `_dialogue` with no answers (a question ends it): FortiOS `execute ping <dest>` and
  `execute traceroute <dest>` (Fortinet cookbook "Running ping and traceroute", CLI
  reference), inside `config vdom` / `edit <vdom>` on a multi-VDOM unit, the VDOM of the
  interface whose network holds the target (Q-63); ArubaOS-Switch `ping <ip> repetitions
  <n>` and `traceroute <ip>` (its Management and Configuration Guide); the 7705 SAR-Hmc `ping
  <ip> count <n>` (Nokia's Basic Command Reference), without traceroute, whose syntax could
  not be confirmed. The Black Box has none. Their answers have not been seen yet (Q-59): they
  are read tolerantly (a statistics line, else replies with a time) and shown as printed.
- **Hops are named by device** where exactly one device of the system has the address (bench,
  network or an interface its file gives it); an address two devices share gives candidates,
  never a guess. A simulated target starts no program and says "Simulated: nothing was
  sent".

### D-129 Forms: fields and buttons aligned, exceptions tagged only (2026-11-27, v96)

Bench feedback (product owner, 2026-11-27): pages looked clumsy, the "Real device" tag was on
everything, and the firmware upload's fields were not aligned. Applied across the app:
- **Environment tag for the exceptions only**: Simulated and Production are tagged; a real
  device on the bench (lab) carries no tag, since that is the normal case (`EnvironmentBadge`).
- **One field layout**: label, then the input, then its help and its error under the input
  (theme `inputWrapperOrder`), so inputs in a grid start at the same height. Labelled form
  fields use the standard size; the small size is kept for tables and toolbars.
- **Fields with a button or status beside them** use `FieldRow` / `Beside`
  (`components/FieldRow.tsx`): aligned at the top, what sits beside starts one label line
  lower, so help, errors and a button's reason under it never move the row.
- **Disabled actions on forms say why** (`ReasonButton`, D-119): New plan's "Check and
  preview", Settings → Templates' download, the troubleshoot buttons.
- **Message boxes**: the "running" kind (spinner) only for something running; facts use the
  settled kind. A safety switch is described by what On means.
- **Firmware**: the upload starts from the device model, the platform is shown under it, the
  version and models side by side, the vendor checksum only when the vendor publishes one
  (else approve with a reason, D-062); the image table shows image, models, status and
  checksum without sideways scrolling, the rarer actions under ⋯. A checksum mismatch shows
  both values and the file's size (nothing stored).
- **Flexi BBU card**: long package names and checksums wrap; the step note says what to copy
  from the portal; step 2 says why no package is offered (not approved yet, or its models do
  not include FSMF; model names compared ignoring case).

### D-130 The Flexi BBU without the browser: ask the unit, ask Nokia (2026-11-27, v97)

**Request (product owner):** after staging the BBU by hand, UNDM should stage it itself. The
product owner is not comfortable with UNDM driving the WebEM pages in a browser, and asked
for research into other ways in, NETCONF in particular.

**Research** (`docs/vendor-support/nokia-flexi-bbu.md`, all unverified): no public source says
the FSMF/SBTS offers NETCONF; Nokia's WebEM User Guide calls WebEM's interface binary and not
for third parties and names the **WebEM Remote Tool** (former BTS CLI) for automation, whose
commands are not public; NetAct uses NE3S/WS; SSH on the FSMF is a service access.

**Decision.**
- UNDM does not build on WebEM's binary interface and does not drive its pages.
- **Ask the unit (built, read-only):** device menu → **Find its management services…**
  (capability `supports_service_discovery`, `drivers/discovery.py`). Without a login, UNDM
  opens a TCP connection to SSH (22), HTTPS (443) and NETCONF over SSH (830) and reads only
  what each presents by itself: the SSH identification line (RFC 4253 §4.2; nothing sent) and
  the portal's certificate (a TLS handshake, no HTTP request). Only if NETCONF answers, and
  with a login a person chooses, **Read its NETCONF capabilities**: one SSH login, the
  `netconf` subsystem, the server's `<hello>` read (1.0 framing), no `<rpc>` sent, a refused
  login not retried. Both are audited (`device.discover_services`, `device.netconf_hello`),
  kept with the observed facts (`extra.services`, `extra.netconf_hello`), refused on a
  production device without the read setting, and SYNTHETIC on the simulated twin. **Copy the
  result** gives plain text to send (no secret). Tests reach only this PC's loopback.
- **Ask Nokia (Q-65):** NETCONF/YANG for software and plan activation, and the Remote Tool
  with its guide.
- **Then the driver**, from what is confirmed: NETCONF from the YANG modules the unit
  publishes (`get-schema`), or Nokia's Remote Tool run on this PC with arguments. The guided
  steps stay as the fallback; first runs that change a BBU wait for a free unit (none yet).
- **First answer (2026-11-27):** the factory-default FSMF offers only its portal (443); SSH
  and NETCONF do not answer (Q-66). NETCONF is not a way in as delivered: the route left is
  Nokia's Remote Tool (Q-65); the reading is repeated once the SCF is active. A guided
  device's page no longer asks for a login or shows the safety switches (it needs none).

### D-131 A 2930F that kept its old password gets the approved one at its console setup (2026-11-27, v98)

**Bench (first full hardware run of Stage a system, new system):** every device staged. The
preconfigured 2930F (BH-DMZ, erased first, D-057) **kept its manager password** through
`erase startup-config`: the approved login was refused and UNDM went on with its current
login, saying "the file sets the approved password". The team file did not: after the load the
login after loading was refused, UNDM logged in with the old login and reported it as ok, so
the switch ended staged on a non-approved password.

**Decision.**
- **Console setup (2930F):** when the switch answers only to the login it has now (after an
  erase or not), UNDM gives it the approved login's password with `password manager`, the two
  questions seen on the bench (as for a switch without a password, D-058), `write memory`,
  confirms the `password manager` line and keeps the approved login as the device's login. Any
  other question stops with the switch's words (nothing saved). The preview says so. Only for
  the user name `manager`.
- **File load:** when the login after loading is refused and the device still answers to a
  login it kept from before staging (`login_after_loading_needed`), the event is a **warning**
  ("not the approved one: give it the approved password on its console"), no longer ok. A
  previous login a person set by hand (D-065) stays ok.
- **Masking:** the bench log masks the modem's unit name (its serial) from its first access;
  the services Copy hides the unit-specific part of a certificate name.
- The wrong sentence "the file sets the approved password" is gone.

### D-132 The Flexi BBU's software through Nokia's RFSTool; the Admin CLI next (2026-11-27)

The product owner found Nokia's RFSTool 2.52 with its user guide on the team's PC. It loads and
activates a BTS software package on an FSMF from this PC, in a console dialogue (y/n per
optional step, then "Do you wish to restore FSMF unit?"), and writes a report per run. It
cannot commission (no SCF). Its package ships Nokia's Admin CLI, the next lead (Q-68).

**Decision (plan, not built yet):**
- UNDM does not ship, copy into its own folder, analyse or change RFSTool; it may run the copy
  the team holds under its Nokia licence, from a folder chosen in Settings (kept in the local
  database only: its path names the PC's user).
- After one recorded dialogue on the bench that changes nothing (Q-69), a software step for
  the BBU runs RFSTool with the approved package in its `BTSSW` folder, answers only the
  recorded questions (an unknown one ends the step with the tool's words, as D-031), chooses
  the load whose name equals the approved package's, confirms, streams the output into the
  plan and reads the report; then waits for the portal. Through the lifecycle (preview,
  approval, real-device and firmware switches, audit), experimental. The guided SCF steps stay.
- The Admin CLI: read-only first, then the SCF if its own help documents it.
- Default account names and example passwords in the guide are not recorded.
- **Bench result (2026-11-27, Q-69):** RFSTool 2.52 cannot reach the FSMF on SBTS 26R2: with
  Service Account SSH enabled its SSH client stops at "Incompatible ssh peer (no acceptable
  host key)". Nothing is built on it; the request to Nokia is for a version that supports
  SBTS 26R2 (or the Admin CLI / Remote Tool). The guided steps stay.

### D-133 A port switched off by "Make room" stays off once the configuration is saved (2026-11-30)

**Bench:** after staging, switch A's port 2 (switched off by B's plan, D-107, unsaved) did not
come back after a power cycle. Most likely A's configuration had been saved in between: the
instructions given for setting A's approved password on its console ended with `write memory`,
which also saved `interface 2 disable`.

**Decision.**
- While UNDM has a port of a device switched off, its device page (caution) and its console
  window say not to save its configuration before it has been switched off and on.
- The Finish checklist, the device page and the bench checklist give the recovery: on its
  console `configure`, `interface <port> enable`, `write memory` (the counterpart of the
  `interface <port> disable` UNDM sends).
- The kept-login messages (console setup and file load, D-131) say to switch the device off
  and on first when UNDM switched off one of its ports.

### D-134 Network addresses its files leave no doubt about are filled in by UNDM (2026-11-30)

**Product owner (bench, first real system in the network):** every address UNDM suggested was
the right one, so why confirm each? Amends D-125, where a person confirmed each address.

**Decision.** When the In the network tab opens on the bench and devices still have no network
address, UNDM fills in each one whose files leave no doubt (D-125's suggestion: the only
address off the bench that allows SSH, else the only one off the bench, else the only one in a
network of the BFW), the BFW first. Read offline; no device is contacted. Each is audited
(`device.network_address_set`, with file, line, reason and `automatic`). The tab lists what was
filled; **Change…** sets another. A device whose files leave a choice, whose suggestion another
device already has, or that has an address already, is left to the person.


### D-135 Each device at its network address and at its bench address, not one or the other (2026-11-30, v101)

**Product owner (bench, the system's network addresses filled in, v100):** "I want the nodes to
be reached via both the network and their default IPs but not one or the other." The system-wide
**Move to the network** of D-125 is gone. Answers: changes may run at either address; UNDM's
own logins at a network address keep the start-up setting; the network address is tried first.
Amends D-125 (one system-wide choice, changes bench-only, production by move) and D-134 (the
addresses are filled in whatever the system's state).

**Decision.**
- **Both addresses.** Each device keeps its bench address and its network address.
  `services/reach.paths` lists the ways to it in the order UNDM tries them: its network address
  (with the network driver, D-127), then its bench address (or its console cable). `reach_of`
  uses the first whose management port answers a TCP connection (1.5 s; the driver's usual port
  where the device has none: the BBU's portal 443), remembers it for the screens, and else
  keeps the one that answered last, naming the address that did not answer in a failed
  connection's message. The screens (`DeviceOut.connection`, with every way in `paths`) never
  probe; the live status dots do, and say at which address a device answered. Simulated devices
  are not probed: their network address first.
- **A network address is tried only through the BFW.** UNDM tries a real device's network
  address only when this PC's address towards it (the system's routing, nothing sent) is in a
  network of the BFW as its file gives them (`through_bfw`). On the bench, with a default route to
  another network (an office Wi-Fi in 10.x), the same address may be a stranger's device, which
  must not get the device's login; the way is then shown with the reason and not tried. The BFW
  is chosen on the In the network tab (`PUT /projects/{id}/network-gateway`, audited
  `system.gateway_set`).
- **Production follows the address used.** At its network address a real device may be on a live
  site, so the rules for production devices apply to that connection (`environment_at`): UNDM's
  own logins there need `UNDM_ALLOW_PRODUCTION_READ_ONLY`; changes need
  `UNDM_ALLOW_PRODUCTION_DEPLOYMENTS` and Real-device changes. Its recorded environment no longer
  changes. A rule that forbids one way makes UNDM use another that is permitted (a plan then runs
  at the bench address); when the device answers only where the rule forbids it, the refusal
  names the rule and why a lab device counts as production there. Ping and traceroute from this
  PC and the SSH and console windows are not UNDM logins and always work.
- **Changes at either address.** Plans, console setup and guided steps are no longer refused
  once a device has a network address. Each kind of plan names what its driver needs: a file load
  needs `CONFIGURATION_APPLY` (the modem's file therefore still goes over its console; its SSH
  driver reads only), firmware `FIRMWARE_UPGRADE`, a restart `RESTART`, a license
  `LICENSE_FILE`. A new unit's first login and **Make room** (it frees the bench address) run at
  the bench address only. A plan records the way it ran (`DeploymentTarget.via`): only a bench run
  that moved the device may update its bench address, and a restart at the network address waits
  for it there.
- **Check all** from this PC checks each address of each device (one row per address, network
  then bench; a network address not tried says why); from the BFW, the network addresses.
- **Migration `c4e8a2f61b97`** drops `projects.reached_via`. A system that had been moved had its
  real devices marked production by the move: they are lab again (simulated devices and other
  systems unchanged).
- Not yet run in a real network. Unknown: a PC that reaches the site through another router than
  the BFW (not in a BFW network) is not offered the network addresses; recorded if it occurs.

### D-136 An SSH window that cannot connect says why instead of closing (2026-11-30, v102)

**Bench (v101, in the network):** the modem's **SSH** button reported "SSH window opened",
but the window flashed and closed. UNDM started Windows' `ssh.exe` directly in a new console,
which closes with its last message when ssh ends; and for the modem (one SSH way, its network
address) it opened the window without checking the address.

**Decision.**
- The SSH window, and pySerial's terminal when the console window uses it, run through
  `undm.window` (`python -m undm.window <what> <program…>`, a list, no shell): when the
  program ends the window stays, says "… ended (exit code N)" (255: the connection itself
  failed) and closes on Enter. PuTTY keeps its own window.
- Before opening, UNDM checks that the address's SSH port accepts a TCP connection (nothing
  sent); if not, it says so, with the address and whether it is the network or the bench
  address, and opens nothing.
- The toast names the address and that the window keeps its last message.
- Why the modem's session ended is **not known yet** (port closed, or Windows' OpenSSH
  refusing the algorithms it offers, or another reason): nothing model-specific is changed
  until its message is seen (Q-70).

### D-137 The modem's SSH window allows the ssh-rsa host key its unit offers (2026-11-30, v103)

**Bench (v102, the modem at its network address, through the BFW):** the window kept ssh's
message: "Unable to negotiate with … port 22: no matching host key type found. Their offer:
ssh-rsa,ssh-dss" (exit code 255). The unit offers only those two host key types; Windows'
OpenSSH client (8.8 and later) switches `ssh-rsa` (SHA-1 signatures) off by default. The key
exchange had been agreed: OpenSSH chooses it before the host key type.

**Decision.** A driver may name extra options for the SSH window
(`DeviceDriver.ssh_window_options`), each from what a real unit offered on the bench. The
7705 SAR-Hmc's SSH driver names `-o HostKeyAlgorithms=+ssh-rsa` (OpenSSH's documented way to
allow it again). `ssh-dss` is not allowed; no other model's window changes. The window does
not check host keys anyway (D-098), so allowing the SHA-1 signature of the host key takes
nothing away that was checked. UNDM's own SSH client (paramiko 3.5, used by Test connection
and Read information) accepts `ssh-rsa` already. If the window then stops at the cipher or MAC,
its message names what the unit offers and that is added the same way. Answers Q-70.

### D-138 Add device: a console-only model needs no address; the button says what is missing (2026-12-01, v104)

**Bench:** system page → **Add device**, a real 7705 SAR-Hmc with its name and login: **Add
device** stayed grey with no reason. The form required an address for every real device, but
the modem is reached over its console cable only (the wizard adds it without one, D-112) and
the API accepts that.

**Decision.** In the Add device dialog the address is optional for a model whose real driver
is console-only (serial console, no SSH); its description says its network address is set on
the In the network tab after staging. **Connects by** follows the driver (console → Serial
console, its portal by hand → HTTPS, else SSH) until a person changes it, and the caution says
how UNDM connects. The button says the first thing missing (model, name, address, a model UNDM
cannot reach for real), like every other button (D-119).

### D-139 No dead ends: every missing file or setting comes with the way to fix it, before the click (2026-12-01, v105)

**Bench:** New plan → the modem → "No file yet: import one (Files page) or generate one from its
settings." with no button, and **Check and preview** ended in a toast; the BBU's Files tab
offered a grey **Generate configuration** ("No intent defined"). The team's files could only be
made in Stage a system, step 2; the device page's generator works from Intended settings and only
for generic models; "Files page" no longer exists. Three read-only audits of every workflow
(plans and files; wizard and system pages; device pages and settings) found about 100 such
places. Product owner: make the app easy to operate; deliver in phases; offer **Generate it**
wherever a file is missing; hide Intended settings for the team's devices; every plan uses
**Approve and run** (two steps only when a second person must approve; phase 2).

**Principles** (each checked by a test where it can be): no dead end (the fix is there, or one
link away); say it before the click (a button that would fail says why); a failure looks like a
failure (red, with the next action); one way and one word per task; after each action, the next
step.

**Phase 1 (v105).**
- **How a device gets its file** (`features/files/FileSource.tsx`): for the team's devices
  (by their role in the system, as Stage a system assigns them) **Generate from the team's
  template (zone N, B number)**, for that device alone (`generate-files` with its role); a
  missing zone or B number is set right there (step 2 and the Files tab show the fields, a plan
  row links to step 1); a missing template links to Settings → Templates. For every device
  **Import a file…** (one label). On New plan rows without a file, the device's Files tab and each
  card of Stage a system, step 2. Files made from a team template say so ("made from the team's
  template"), not "imported".
- **Intended settings** (the generic intent generator) is not shown for the team's models
  (FortiGate 101F, 2930F, Black Box, modem, BBU); other models keep it, renamed **Make from its
  Intended settings**, with a reason when they have none.
- **Checks before the click** (`features/plans/readiness.ts`), on New plan and Stage a system's
  Check and run: a device that cannot load a file (the BBU: staged by hand) cannot be ticked and
  says why; no file; a file with problems or blocked; a setting the file needs that is not set
  (the API now returns `missing_settings` with the place, e.g. the HTTPS certificate → Settings →
  Certificate); the login after loading where it is required (FortiGate, Black Box, a switch that
  kept its old password), with the shared login picker; the safety switch, with its in-place
  turn-on; a first-login step without the device's login. The FortiGate forms list only the
  devices that can do them and say what is missing.
- **Failures look like failures**: Test connection, Read information, Back up now and the bulk
  actions show red with the reason (a refused login says where to choose it); bulk actions try
  every device and name those that failed.
- **Places that exist**: messages name Settings → Templates / Certificate / Logins / Your name
  and appearance / About, never "For all systems", "Project settings", "Files page" or "Drivers
  page" (frontend conventions rule `stalePlaces`, backend `tests/test_place_names.py`). The
  console setups, Add device and New plan use the shared login picker.

Phases 2 (one way and one word: Approve and run everywhere, reasons on every disabled button,
one glossary) and 3 (next steps, no developer talk) follow.

### D-140 Stage a system, step 1: the right device in each role, and its file made on its card (2026-12-01, v106)

**Bench (after v105):** step 1 showed no file generation ("still not locating the file
generation"), and the BH-DMZ switch sat in the **OOBM port 3** card: devices added outside the
wizard carry a free-text role, so the two 2930F were matched by address and then by order, and
generating would have given the BH-DMZ switch the LTE switch's file.

**Decision.**
- Roles carry the team's name (BFW, Tetra switch, BH-DMZ switch, LTE switch), shown with the
  model on every card ("BH-DMZ switch · Aruba 2930F (OOBM port 2)").
- `assignRoles` matches the two 2930F by the team's name in the hostname (BH-DMZ → OOBM port 2,
  LTE → OOBM port 3) after the role the wizard gave and before the address and order fallbacks.
- Where a model has two devices, the card has **Which device**: the device chosen gets the role
  (its `role` is the role's title), the one it replaces gets the other role.
- Each card shows **Its file** (the template it uses, the latest file and where it came from) with
  **Generate from the team's template** and **Import a file…**; what is made or imported there is
  chosen for step 2. Step 2 still makes them all at once.

### D-141 One way and one word: Approve and run everywhere, a reason on every disabled button (2026-12-01, v107)

**Context.** Phase 2 of the workflow audit (D-139): the same task worked differently by page
(Approve, then Run plan, then Confirm on a plan page; Approve all steps on the staging page; one
press in the wizard), about forty buttons were grey without saying why, the B007 field was
called "System" (the word for the set of devices), and a staged model had two ways to its
console setup and its plan.

**Decision.**
- **One decision on every plan** (`features/plans/Decision.tsx`, `soloApproval.ts` `decisionFor`):
  a plan waiting for approval has one button, **Approve and run…**, with the same dialog as the
  wizard (what happens, the real devices named, the safety switch with its turn-on, the window,
  who approves). Only when a second person approves a firmware plan is approving its own press
  (**Approve…**) and **Run…** the next one. When the maker cannot approve at all (the rule is fixed
  in the start-up file) the button is grey and says so. **Run** is blocked, with the reason, while
  the safety switch it needs is off; the old Confirm never was.
- **Every disabled button and menu item says why** (`ReasonButton`, new `ReasonMenuItem`): the
  conventions rule `silentDisabled` is 0 (a button only busy with its own action is exempt). An
  action with nothing to act on is hidden instead (Clear with no selection, Clear it with no
  network address, Remove with no certificate).
- **One word**: the B007 field is **B number** (Stage a system, Settings → Templates, the PCI
  table, the backend messages); "Retrieve device information" → **Read information**; "Save
  intent" → **Save the intended settings**; the status dot says "No address yet". The synonyms
  rule now also refuses these old words. The wizard's file values use the shared login picker.
- **One way per task**: for a model Stage a system stages, the device menu's **Console setup**
  opens it in the wizard (step 3, returning there) and **Make its plan in Stage a system…** opens
  its Run card; other models keep the console tool and New plan. **Ping and traceroute…** is one
  item. **Add device** follows the system: real devices unless the system (or its wizard) is a
  practice one; a team model gets a **Role** list with the team's names, and the role's bench
  address and default login, as the wizard's Add it does.

Phase 3 (next steps after each action, no developer talk) follows.

### D-142 A next step after every action, and no developer talk (2026-12-01, v108)

**Context.** Phase 3 of the workflow audit (D-139): many results and empty states ended without
saying what to do next ("Go on to step 4.", "Still to do in step 4", "Stage a system makes them",
"No devices yet"), and some messages showed internal names (start-up variables such as
`UNDM_ALLOW_PRODUCTION_READ_ONLY`, `get_facts`, "deployment", "credential", "repository",
"bootstrap", plan states such as `awaiting_approval`, raw capability and link-mode names).

**Decision.**
- **Next steps as links or buttons**: the wizard (Next is grey with a reason until a device is
  added; login hints, the FortiGate license, Go on to step 4, Still to do in step 4, step 2 in the
  guided run, Back to Files and firmware after a failed check); the staging plan page (Back to
  Stage a system, Next: the report, Make a new plan); a plan page's outcome (its staging plan, the
  real upgrade after a dry run, a new plan after one that did not complete); Home (the tiles open
  their filtered plan list, staging steps open their staging plan, the step's name, an empty Home
  leads to Stage a system); the system page, Plans and Topology empty states; the import of a
  system (its Logins tab, the Firmware page); Templates (after an import: make the files in Stage a
  system); Firmware (Images tab, device page, Plans page, the way back to Stage a system, the
  approval says plans can use it now).
- **Production devices in Settings → Safety**: the two start-up settings that govern devices at
  their network addresses (Log in to production devices, Plans on production devices) are shown
  there, on or off, with the line to add or delete and a copy button; a switch fixed at start-up
  says the same. Every other place (network tab, troubleshoot, device page, finish checklist,
  backend messages) names them and links there instead of naming variables or files.
- **The safety switch before a restart or license plan**: the dialogs show it, with its turn-on,
  and the button says why it is grey.
- **Plain backend messages**: operations by what they do (`OPERATION_WORDS`, e.g. "UNDM cannot read
  its information on this model"), plan states in words ("it is approved"), "plan", "login",
  "system", "console setup" and the Firmware page instead of deployment, credential, project,
  bootstrap and repository.
- **Plain frontend words**: every capability has words (a test reads the backend's list), the
  device log names a plan's step ("Make room · Change"), validation results say Error/Warning and
  the setting, link modes and device categories in words, the audit log names logins, images and
  templates, the console log "(passwords masked)" instead of a sanitized transcript, and the edit
  form's driver field says what it is; a team model's role is chosen from the team's roles.

Phases 1–3 of the audit (D-139, D-141, D-142) are done.

### D-143 The Flexi BBU's SCF can be downloaded wherever it is shown (2026-12-01, v109)

**Bench:** the BBU is staged by hand in its own portal (D-117), outside UNDM, so the person needs
its SCF as a file. UNDM handed it out only in step 4 once the SCF step was the next one (after the
portal check and the software step were recorded) and in step 2's zip; the device's Files tab
downloaded a `.txt` copy of the stored text under another name.

**Decision.** One **Download the SCF** button (`features/files/ScfDownload.tsx`) for a device staged
by hand, using the existing byte-exact download (`GET /api/devices/{id}/guided-file/{version}`:
the SCF's own name, written as the team writes it, the same bytes as step 2's zip):
- Stage a system, step 1: on the BBU's card as soon as it has a file;
- step 2: under its SCF;
- step 4: **For the portal** at the top of its card from the start — the software package and the
  SCF — besides the links in the steps;
- its device page, Files tab: the Download button and each row's download;
- its device menu (⋯): **Download its SCF**, or the reason when it has none yet.
No backend change. Other devices keep their downloads as before.

### D-144 A new configuration on a staged device (a live site), the way its model takes it (2026-12-01, v110)

**Person (2026-12-01):** "for the fortigate, there was a flow to load new configuration when a
configuration is already been loaded. did you still keep it … please do same for all the other
nodes where further actions needs to be performed on already staged network devices on a live
network." The FortiGate flow (D-070, D-071: restore the base file, then load the site file) was
kept in the backend, but since v107 the device menu sent every team model to Stage a system,
which is built for new units (first login on by default, choices per browser), and the D-071
form was folded away on New plan. Answers: the FortiGate only as base then site; the BFW may
be reloaded at its network address too, with a warning; one entry per model in the device menu.

**Decision.**
- **Device menu:** a team model has **Stage it in Stage a system…** (a new unit) and **Load a new
  configuration…** (a configured unit; the BBU: **Load a new SCF…**), opening
  `/devices/{id}/reload`. The Files tab's "Make a plan with this file…" and a failed plan's
  "Make a new plan" lead there for team models. Other models keep New plan.
- **The page follows the model** (its Stage a system role):
  - **FortiGate:** base file, then site file, as one plan (`features/plans/BaseThenSite.tsx`, also
    used by New plan's staging form): no first-login step, backups not offered, the newest file
    of each kind chosen (each file's kind read from its report), login after loading required
    for a real 101F and filled from Settings → Logins with the tunnel key.
  - **Black Box, 2930F, modem:** one file as one plan (`OneFile.tsx`); its kind sets replace or
    additions (D-032).
  - **BBU:** by hand (`ScfByHand.tsx`): make or import the SCF, download it (D-143), open its
    portal, then **Record the new SCF**: the earlier file step and the steps after it are undone
    and recorded again with the person's notes (existing guided API; the audit log keeps both).
- **What each model says before a reload** (`reload_notes`, `reload_network_note` on the driver
  class, in `/api/drivers`), only from the docs and the bench: the FortiGate's base-then-site and,
  at its network address (untested), that after the base restore it is reachable only at its mgmt
  port, so the plan may stop after step 1; the Black Box's replace and restart (passed over an
  earlier load); the 2930F's untested `no tftp client` caution with the console-erase way out
  (D-057); the modem's console cable and additions only (untested over an earlier load); the
  BBU by hand.
- **On a live site** (`LiveSiteHint`, also in the approve dialog): for a real device with a network
  address, which address UNDM tries and that a plan there needs Plans on production devices
  (on/off, Settings → Safety), else its bench address; the modem's file goes over its cable.
- **A reload leaves a finished system finished:** `POST /staging-plans` takes `reopen_system`
  (default true, Stage a system unchanged); the reload page sends false. Configuration plans
  never reopened it.
- Not yet run on hardware: any reload at a network address (D-135), a reload on a staged 2930F,
  a modem load over an earlier load.

### D-145 A shorter device menu that fits the window and scrolls (2026-12-01, v111)

**Bench (v110):** the ⋯ menu of a FortiGate on the system page had about 20 items and ran past the
bottom of the window; scrolling did not bring its last items into view.

**Cause:** the menu opened below its button with no height limit. Mantine's flip keeps the first
placement when the menu fits on neither side (`fallbackStrategy: 'initialPlacement'` while
the placement is locked), so a long menu near the bottom stayed below the window.

**Decision.**
- `DeviceMenu`: Floating UI `flip` with `fallbackStrategy: 'bestFit'` (the side with more room),
  `shift`, and `size` (height capped to the space there, 8 px margin). The dropdown scrolls
  inside itself (`overflow-y: auto`). The same menu everywhere: table, tree, In the network
  tab, device page, right-click.
- Five items removed, their work still one click away:
  - **Copy network address** and **Copy bench address**: the addresses are in the menu's header
    line, and the device page's Overview now has a copy button next to each.
  - **Wait until it answers**: the system page's live dots show the same, and restarts by plan
    wait by themselves.
  - **Files and compare** and **Device log**: tabs of the device page.
- One divider before Edit and Delete.

### D-146 A file the device never asked for: say why, end Failed, and choose where a plan runs (2026-12-02, v112)

**Bench (v111):** the Tetra switch (LIG1014A) ran the approved firmware in its primary bank, but
its alternate bank still held the old one. A firmware plan with "Also write the approved version
into the backup slot", run while UNDM reached the switch at its network address through the BFW,
ended **Needs attention**: "secondary failed: The switch did not request the image from UNDM's
TFTP server (no output for 20 s). Its answer is below; …". The switch printed nothing, and
nothing was below.

**What the code showed.**
- No TFTP request was accepted (a broken transfer reads "Transfer incomplete"). The switch is
  told to fetch from this PC's address towards its network address; the file server serves the
  file only to that network address. A request it refused (another source address, e.g. the BFW
  translating it, Q-62; or an unknown name) was answered with an error and recorded nowhere, so
  a blocked path (this PC's firewall on the adapter towards the BFW, the BFW's policy for UDP 69,
  the switch's route) and translation looked the same.
- A secondary write that changed nothing ended Needs attention, with the 2930F's words
  ("show flash", "restarting it from secondary") for every model.
- On the LIG1014A writing the alternate bank is a second `firmware upgrade` and the switch
  restarts (D-110); nothing said so before approval.
- No plan could choose the bench or the network address.

**Decision.**
- **What reached this PC:** the file server keeps the last 200 refused requests (source address,
  file name, reason) and logs every request; a job reads those for its files
  (`TransferSession.refused`, part of the driver's `FileServer` protocol).
- **One message when a device does not ask for its file** (`SshCliDriver._not_requested`), used by
  the LIG1014A (image and file), FortiOS and the 2930F (file and image): the address it was told
  to fetch from and the one UNDM serves it to; a refused request from another address is named
  ("something between them changes the device's address … Run the plan at its bench address");
  otherwise "No request for it reached this PC: check this PC's firewall (inbound UDP 69) and
  that the device can reach …"; what the device printed, or "It printed nothing"; "Nothing was
  changed". At a network address the plan adds the network checks (the BFW must let the device
  reach this PC on UDP 69, this PC's firewall must allow it on the adapter towards the BFW, or
  Where it runs: Bench address only). The device-output event is always written.
- **`UNDM_TFTP_HOST` set to one address** that is not this PC's address towards the device:
  refused before anything is sent to the device, with both addresses named.
- **The LIG1014A waits 60 s for its first request** (was 20 s, the quiet time of a command), so a
  slower request or the switch's own error is not cut off.
- **The LIG1014A's second upgrade needs its own request:** the record of the first bank's fetch
  of the same file, in the same plan, no longer counts as the alternate bank's (it made UNDM wait
  for the whole firmware time and judge the earlier transfer), as the 2930F already did.
- **An honest outcome:** a device whose only step was the secondary write and that changed
  nothing ends **Failed**, not Needs attention.
- **The words per model** come from the driver: `secondary_check_note` (LIG1014A: "show version",
  Active and Alternate Image; 2930F: "show flash") and `secondary_restarts` (LIG1014A: the preview
  says "the device restarts to write it").
- **Where it runs (product owner, 2026-12-02: choose per plan).** New plan, Load a new
  configuration (FortiGate base then site, one file), the firmware upgrade plan and Load license
  show **Where it runs** when a chosen device has a network address (not for a file that goes
  over the console cable): **Network address first** (D-135, the default) or **Bench address
  only**. Stored on the plan (`deployments.via_choice`, migration `e5b2d8c41f07`); only that
  address is tried, its safety rules apply, and an address the device does not have is refused.
  Bench work (first login, Make room) stays on the bench. Each device of a plan keeps the way and
  address it was reached at (`deployment_targets.via`, `.address`), shown on the plan page. The
  API also takes "network" (network address only); the UI does not offer it.
- Not yet run on hardware: any file transfer through a BFW. Whether the BFW translates addresses
  (Q-62) is still open; the next run at a network address will show it.

### D-147 Why a device's file request does not arrive: this PC's firewall and the BFW's files, read only (2026-12-02, v113)

**Bench (v112, 14:33 UTC):** the Tetra switch's backup bank, run at its network address through
the BFW, ended **Failed** as D-146 intended. The switch printed "Download of /<file> from <this
PC> failed: Operation timed out", and UNDM's file server recorded no request at all, accepted or
refused. So the switch sent its request and something dropped it on the way: the BFW (Fortinet:
"Traffic flow initiated from each direction requires a policy"; the policy that lets this PC
reach the switch over SSH does not let the switch start TFTP towards this PC) or this PC's
Windows firewall on the adapter towards the BFW.

**Decision (product owner, 2026-12-02: check both, read only).**
- **The message says what happened:** "UNDM's file server got no request for the image from the
  switch"; when the device's own words say it tried (this PC's address with failed, timed out,
  unreachable): "The switch tried to fetch it, but its request did not reach this PC: something
  on the way drops it, this PC's firewall (inbound UDP 69) or, through the BFW, a missing policy
  …". No double full stop.
- **This PC** (`services/pc_firewall.py`, Windows only): one fixed PowerShell script, started by
  its full path without a shell or window, reads the adapter that holds this PC's address
  towards the device, its network profile, that profile's firewall settings and the enabled
  inbound rules for UNDM's own Python or any program, UDP or any protocol, with their port and
  address filters (active policy store, so group policy counts). UNDM decides: firewall off; all
  inbound rules ignored; a matching block rule (wins over allow rules); a matching allow rule;
  no rule with default Block → blocked, with a `New-NetFirewallRule` command to copy (UDP 69,
  this program, this profile, this PC's address, the device's address); a keyword UNDM does not
  evaluate → cannot tell. UNDM never runs the command. Every cmdlet, parameter and value is
  from Microsoft Learn (cited in the module).
- **The BFW** (`drivers/fortinet/policies.py`, offline, through the driver hook
  `file_path_verdict`): the files UNDM holds for the BFW (those it loaded, else its latest),
  base then site, merged; interfaces, zones, static routes, addresses and groups, custom
  services and groups, and the policies in file order. The answer: allowed by policy N (and,
  with `nat enable`, that the request then arrives from the FortiGate's address and UNDM refuses
  it, Q-62); denied by policy N; no policy (FortiOS denies traffic no policy matches); or cannot
  tell, naming what (a VIP, a predefined service not in the file, users, negation, Internet
  services, another VDOM). Always "in <BFW>'s files …, not its running configuration". From
  Fortinet's FortiOS 7.4.0 CLI reference and administration guide; what was not found there is
  said with each answer as UNDM's assumption (Q-71).
- **Where it is shown:** after a plan in which a device at its network address never asked for
  its file, two events: "Checked this PC: …" (with the command) and "Checked the BFW's files:
  …". On the device's Troubleshoot tab, **File transfers to this device** → **Check the way for
  file transfers** (`POST /api/projects/{id}/troubleshoot/transfer-check`, audited as
  `troubleshoot.transfer_check`), with Copy. A simulated device: this PC is not checked.
- **A configuration plan whose device did not take its file ends Failed** (as firmware plans
  since D-146): nothing to roll back, and a rollback would need the transfer that just failed.
  The network hint (D-146) is shown for configuration plans too.
- Not yet run on the bench: both checks are tested with canned PowerShell answers and synthetic
  FortiOS files only.

### D-148 File loads at a network address: wait like firmware, say the switch started, show the checks on its row (2026-12-03, v114)

**Bench (v113):** the Tetra switch's file, at its network address through the BFW, ended
**Failed**, nothing changed: "UNDM's file server got no request for the file from the switch (no
output for 20 s) … It printed: % Loading /<file> from TFTP server <this PC>". The person reported
both checks of D-147 as "open or cannot tell".

**What the code showed.**
- The Black Box file load gave up after 20 s of silence (`command_quiet`): the switch was still
  "Loading". Firmware got 60 s for the first request in D-146; the file load did not. (The
  FortiGate and the 2930F already wait 60 s.)
- "% Loading … from TFTP server <this PC>" shows the switch started fetching, but only words like
  failed or timed out counted as "tried".
- The check results were only in the event log, below the device's row the person reads.
- When UNDM had not loaded the BFW's files, the BFW check read only the newest single file: a
  site file alone lacks the base file's services and objects, so it often could not tell.

**Decision (product owner, 2026-12-03: better waiting and messages).**
- The Black Box file load waits `first_request_wait` (60 s) for the switch's first request, as its
  firmware step does; an earlier fetch of the same file does not count.
- Words naming this PC's address with loading, download or fetch: "The switch started fetching it
  from <this PC>, but its request did not reach this PC: …".
- The BFW check reads, when UNDM did not load the BFW's files, its newest complete file and its
  newest site file together, and names both.
- When neither check shows what drops the request (this PC allowed, off or cannot tell; the BFW's
  files allow it or cannot tell): a third line, "Checked both: Neither check shows what drops the
  request …", with the other causes (the BFW's running policies differ from its files; the device
  does not send the request through the BFW) and, from the BFW's driver (`capture_hint`), a
  read-only command to run in the BFW's SSH window while a plan waits for the file: `diagnose
  sniffer packet any 'host <device> and port 69' 4 20 l` (FortiOS 7.4 administration guide,
  "Performing a sniffer trace or packet capture"; the filter's form is UNDM's assumption, Q-71).
  UNDM never runs it. The Troubleshoot card shows the same line.
- The plan page shows a device's "Checked …" lines on its row, with the command in a block to copy.
- Loads on a live site run with Where it runs: Bench address only until the team or IT opens the
  path through the BFW (a policy from the device's network to this PC for TFTP, UDP 69, and a
  firewall rule on this PC). Not yet run on the bench.

### D-149 The checks of a file request that did not arrive run before the plan ends (2026-12-03, v115)

**Bench (v114, 08:15 UTC):** the Tetra switch's file load at its network address failed as
expected ("The switch tried to fetch it … % TFTP load error: Operation timed out"), but the pasted
event log had no "Checked this PC" or "Checked the BFW's files" lines.

**Cause (code):** the checks ran after the plan had ended (`DeploymentService` after its final
commit). Reading this PC's firewall can take up to a minute, and the plan page refreshes only
while a plan runs, so the lines were added after the page stopped refreshing, at the end of the
log, after "failed".

**Decision.** The orchestrator takes an `explain` callback from the service (no service import in
the orchestration layer). In both failure branches, for a device at its network address whose
file request did not arrive, it says "checking why: …" and records the check lines **during the
run**, before the plan's final state: the page keeps refreshing and shows them as the latest step
and on the device's row. A check that raises is one warning line; the plan still ends Failed. The
step after the run is removed.

### D-150 The Black Box takes its firmware and its file through its web page at its network address (2026-12-03, v116)

**Bench:** at its network address, through the BFW, the Tetra switch never received a file by
TFTP (it fetches from this PC; that direction is blocked, D-146 to D-149). The person uploaded the
firmware through the switch's own web page from the same laptop, and it worked ("Firmware update
in progress … The system will restart after the update"). That direction, this PC to the switch,
is the one the BFW lets through, as for SSH.

**What the switch's pages send** (their own source, read on the bench without uploading, Q-72):
- **Login:** HTTP Basic (`Authorization: Basic …`), over HTTPS with a certificate the browser
  does not trust. The switch's clock is not set (2017).
- **Firmware** ("Software Upload"): `GET /config/firmware`, then `POST /config/firmware`
  (`multipart/form-data`, file in `firmware`; "Force Cool Restart" `coolstart` unticked: not
  sent).
- **Configuration** ("Upload Configuration"):
  - `GET /config/icfg_conf_get_file_list?op=upload` answers `OK*<file>*…*`, `ERR_LOCK` or
    `ERR`;
  - then `POST /config/icfg_conf_upload` (`file_name`, `merge`, `syntax_check`,
    `source_file`).

**Decision (product owner, 2026-12-03: record once, then automate; the web page at the network
address, TFTP at the bench address; Force Cool Restart unticked).**
- **Choosing the web page:** a driver with the new capability `WEB_FILE_UPLOAD` (the LIG1014A)
  gets `file_transport = "web"` from the service when the plan runs at its network address. No
  TFTP server is started for it.
- **Firmware through the web page:**
  1. the page's own request, then the form with the image;
  2. the restart the switch starts by itself, detected as after a TFTP upgrade (session closed
     or SSH port down);
  3. the plan's usual steps: wait until it answers, then `show version`.
  
  The backup bank is the same upload a second time.
- **File through the web page:**
  1. the file list (`ERR_LOCK` → refused: another I/O operation is in progress; no
     `startup-config` → refused);
  2. the upload into `startup-config` (replace: `merge=false`, `syntax_check=false`);
  3. an answer with error words → not restarted;
  4. else `reload cold` over SSH, as after a TFTP load.
  
  The proof is the existing check after the restart (its name and the file's lines). The
  switch's answer text to an upload is not yet known on the bench; it is recorded as device
  output.
- **Its certificate:** pinned, because a self-signed certificate on a switch whose clock is not
  set cannot be checked by chain or dates.
  - The SHA-256 of the certificate seen first is kept for the device
    (`observed_facts.web_certificate_sha256`, audited `device.web_certificate_pinned`).
  - A different one is refused **before the login is sent**.
  - **Forget its web certificate…** on the device menu (a person's decision, audited, e.g.
    after the unit was replaced): the next upload keeps the one it shows then.
- **The login:** sent only over that checked connection; never in a message, event, log or the
  audit.
- Not yet run by UNDM on hardware.

### D-151 The Black Box web page is asked as its own pages ask it (2026-12-03, v117)

**Bench (v116, 11:29 UTC):** the first UNDM upload through the switch's web page (a configuration
load at its network address) stopped at its first step, and nothing was changed. The file list
`GET /config/icfg_conf_get_file_list?op=upload` was answered **302 Found** ("Redirect … Please
continue here"), not `OK*…`. UNDM had not recorded where it was sent, and had not followed it.

**What the pages' helper shows** (`lib/ajax.js`, `loadXMLDoc`, pasted by the person):
- every page request is a GET with `If-Modified-Since: 0`;
- the browser follows redirects by itself;
- the answer header `X-ReadOnly`: `"null"` sends the page to `insuf_priv_lvl.htm`, `"true"`
  makes it read only;
- `configURLRemap` would remap the address, but it is not defined in `lib/config.js` (the
  person searched it).

**Decision.** UNDM's requests now carry what a browser on those pages sends:
- **`If-Modified-Since: 0`** on every GET.
- **Redirects are followed:**
  - only on this switch, over HTTPS (same address and port), at most 3; anything else is
    refused, and the login is not sent there;
  - after the upload POST, a 302/303 becomes one GET to its target, whose words are the
    switch's answer;
  - a 307/308 is not posted again.
- **Cookies** the switch sets are kept for the job and sent back. Their values are never shown,
  only their names in the plan's notes.
- **`X-ReadOnly`** `"null"` or `"true"` → refused before any upload ("too few rights", "may
  only read").
- **Failures** name the status, every redirect followed and the first words of the answer.

Whether this is what the switch wanted is known only from the next bench run. A retry is safe:
it stops at the file list if the switch still redirects, before anything is uploaded.

### D-152 The Black Box web page: the page first, as a browser names it, answers unpacked (2026-12-03, v118)

**Bench (v117, 12:56 UTC):** the configuration load at the Tetra switch's network address
stopped at the file list again, and nothing was changed. The switch answered the list request
`302 → /` (its start page). v117 followed it, and the start page came back gzip-compressed;
UNDM showed its bytes.

**What a browser does that UNDM did not:**
- it opens the page (`icfg_conf_upload.htm`, `upload.htm`) before its script asks the switch
  for data;
- it names that page in `Referer` (the bench screenshot showed referrer policy
  `strict-origin-when-cross-origin`, which sends the full address to the same site), and adds
  `Origin` to a form post;
- it unpacks compressed answers: the switch compresses even unasked (`top.css`:
  `Content-Encoding: gzip`).

**Decision.**
- Configuration: `GET /icfg_conf_upload.htm`, then the list, then the form post.
- Firmware: `GET /upload.htm`, then `GET /config/firmware`, then the form post.
- Each request of a page carries `Referer` to that page, `Accept` as a browser sends it for a
  page or a script request, and `Accept-Encoding: gzip`. A form post adds `Origin`. UNDM does not
  pretend to be a browser (no browser `User-Agent`).
- Answers are unpacked when compressed. A message shows readable words only; never binary.
- A data request that lands on the start page is said as such: "the switch sent UNDM to its
  start page (302 → /, titled …) instead of …".

Which of these the switch requires is still to be seen. The browser's own request headers for
the list were asked for. A retry stops at the list, before anything is uploaded, if the switch
still refuses.

### D-153 The Black Box web page: its start page first, its session cookies sent back (2026-12-03, v119)

**Bench (v118, 13:04 UTC):** the switch still sent UNDM's request for its file list to its
start page (`302 → /`). Nothing was changed.

**The browser's request headers for the list (bench, 13:13 UTC, answered 200):** `Accept: */*`,
`Accept-Encoding`, `Accept-Language`, `Authorization: Basic …`, `Cache-Control: max-age=0`,
`Connection: keep-alive`, **`Cookie` with two cookies, `seid` and `sesslid`** (values not
recorded), `If-Modified-Since: 0`, `Referer` to `icfg_conf_upload.htm`, the browser's
`Sec-Fetch-*` / `Sec-Ch-Ua*` and `User-Agent`. The answer: `200 OK`, `Content-Type: text/html;
charset=iso-8859-1`, `Transfer-Encoding: chunked`, `Cache-Control: no-cache`, not compressed.
Everything UNDM sends since v118 matches, **except the cookies**: UNDM had none. A browser opens
the switch's start page (`/`) and its frames (`top.htm`, `navbar.htm`, `main.htm`) before any
page; UNDM opened only the upload page.

**Decision.**
- UNDM opens the start page first, then the frames it names (on the same switch, `.htm` only, at
  most four), or, when it names none (its script may write them), the three a browser loaded on
  the bench. Then the upload page, then the page's own request, then the form. Every cookie the
  switch sets on any of these is kept for the job and sent back with each later request.
- If a request of the page is still sent to the start page and the switch set a cookie on the
  way, UNDM opens the page and asks once more, as a person clicking the page again would. Never
  more than once.
- The message for a request sent to the start page names the cookies the switch gave UNDM
  against the two a browser sends: "it gave UNDM no cookie (a browser on its page sends seid and
  sesslid)". Names only, never values.
- An upload answered with a redirect to the start page is no answer: the plan fails with "UNDM
  cannot tell whether it took it", and the switch is not restarted.
- `X-ReadOnly` is read on the answers to the page's own requests and the form, as its
  `lib/ajax.js` does, not on a page a browser opens.
- Not done: no browser `User-Agent` or `Sec-*` headers (UNDM does not pretend to be a browser),
  and still one connection per request.

**Still unknown (Q-72):** where `seid` and `sesslid` come from: a `Set-Cookie` of the switch (on
which answer) or the pages' scripts. If v119 still stops, its message says whether the switch set
UNDM any cookie, and a search for `sesslid` in the browser's loaded sources (F12 → Sources →
Ctrl+Shift+F) shows a script that sets it.

### D-154 The Black Box web page: UNDM makes the session cookies its start page's script makes (2026-12-03, v120)

**Bench (v119, 13:25 UTC):** UNDM opened the switch's start page, its frames and the Upload
Configuration page, and the switch set no cookie on any of them. It sent the file-list request to
its start page again. Nothing was changed.

**What makes the cookies:** the browser's Sources search for `sesslid` found it in the start
page itself (`/`, an inline script near its top, two matches in the same block). The switch
never sends these cookies; the page's script makes them in the browser:
- if the browser holds no `seid` cookie, it sets `seid` to a random whole number
  (`Math.floor(Math.random() * N)`);
- if it holds no `sesslid` cookie and the page's address starts with `https://`, it sets
  `sesslid` the same way.

The bound N was cut off in the screenshot. The browser's values had 9 digits.

**Decision.**
- After the start page, UNDM reads its script and finds every cookie it makes in that form,
  with its N, at run time. A cookie the script makes in any other way is not made; UNDM names it
  in the message.
- For each such cookie the switch has not set, UNDM makes a random whole number below N from a
  secure source (`secrets.randbelow`). It keeps it for the job and sends it with every later
  request, as a browser does. `sesslid` is made too: UNDM always uses `https://`.
- Never shown: a message, note or event names the cookies, never their values.
- If the switch still sends a request to its start page, the message says that UNDM sent the
  cookies the start page's script makes.
- Everything from D-153 stays: the start page first, one more try, an upload answered by the
  start page.

**To be seen on the bench:** whether the switch now answers the list. The file upload and the
`reload cold` follow, as in D-150.

### D-155 The Black Box's session cookies: the whole value as its start page writes it (2026-12-03, v121)

**Bench (v120, 13:48 UTC):** UNDM found both cookie lines in the start page the switch sent it,
but did not read their value. The message said "its start page makes the cookies seid, sesslid
in a way UNDM does not read". The switch sent the list to its start page again, and nothing was
changed.

**The lines (pasted by the person):** each value is
`Math.floor(Math.random() * 1000000000 + 1)`, a whole number from 1 to 1,000,000,000. v120
read only `Math.floor(Math.random() * N)`, without the `+ 1`. The conditions are as seen
before: `seid` when the browser holds none; `sesslid` when it holds none and the page's address
contains `https://`.

**Decision.**
- UNDM reads `Math.floor(Math.random() * A + B)`, with `B` an optional whole number. It makes
  `B + secrets.randbelow(A)`, the same range as the page.
- A and B are read from the page at each run.
- Any other form is still not made, and is named in the message. UNDM does not guess and does
  not run the page's script.
- Everything from D-153 and D-154 stays.

**Bench (v121, 14:05 UTC): it works.**
- The switch listed its files and took the configuration upload. Its answer was "Upload
  successfully completed."
- It restarted with `reload cold` and answered again after about 30 s, with the same serial
  number.
- It runs the file's name, and 190 of the file's 192 lines appear in `show running-config`.
- The two not shown, `ip http secure-server` and `ip http secure-redirect`, are warnings
  (Q-73).
- This is the first configuration load at a network address through the switch's web page. The
  driver stays experimental. The firmware path through the web page is not yet run on the bench.

### D-156 The modem's file loaded over SSH at its network address (2026-12-03, v122)

**Asked:** load the modem's configuration over the network, as the Black Box's now is. The
product owner chose: over SSH, UNDM loads only a file that keeps the address UNDM reaches the
modem at, and its current login; otherwise it says to use the console cable.

**Decision.**
- `ssh.nokia.sar` (D-127) now loads the file. It is the console load (D-116), unchanged, over
  the SSH session: the file's lines one at a time, a stop at the first refused line (nothing
  saved), `admin save` (must answer "Completed."), then a new login with the modem's login and
  a check of its system name and "Changes Since Last Save: No". Merge only.
- Before anything is sent, a file is refused over SSH when one of its interfaces gets another
  address in the network of the address UNDM reaches the modem at. That line would end the
  session halfway through the load, with part of the file applied and nothing saved. The
  message names the file line and says to load it over its console cable.
- The login rules of the console load stay: the template's password slot takes the login's
  password; a password written in the file must be the login's password.
- A network driver may change only what its bench driver changes (contract test).
- At the network address the modem counts as a production device (D-135): the plan needs
  Plans on production devices and Real-device changes.
- **Where it runs** (D-146) offers the modem "Network address first" (over SSH, else its
  console cable) or "Console cable only". The live-site line says the same, with the modem's
  note. The choice is shown when the driver at the network address can do what the plan needs.

**Not yet run on a modem.** What SSH does with a long load (an idle or session timeout, a slower
answer per line) is not known (Q-74). The file check reads only `interface "…"` / `address
a.b.c.d/nn` lines; a line that shuts the interface down or changes its route is not detected.
