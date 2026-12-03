# Bench run: one system through "Stage a system" (wizard)

First real run of the wizard (D-085) on a full system. The units for this run:
- FortiGate 101F, factory default
- Black Box LIG1014A, factory default
- Two Aruba 2930F, at least one preconfigured with a known password that is not the
  approved one

Everything below uses placeholders. Never type real names into this file.

After **each device**, open **Bench log…** (system page, or the wizard's Report step),
read it, and send it. It replaces screenshots: it lists every step and what the devices
printed, with addresses, serials, names and logins masked (D-090).

## What is new in v94 (the screens moved; nothing about the devices changed)
- **Sidebar:** Work (Home, Stage a system, Systems), Setup (Firmware, Settings), Advanced
  (Devices, Plans, Console tool, Topology, Audit log). Old bookmarks still open.
- **Home → Set up once** lists what is still to set (your name, logins, default logins with
  the modem's, templates, PCI table, certificate, approved images), each with its button.
  **Stage a system** goes back to the system you left, at its step.
- **Settings** tabs: Logins, Templates, Certificate, Safety, Your name and appearance, About.
- **Step 1:** the zone and system save by themselves ("Saved"); **Add all missing devices**.
- **Step 2:** the only approved image that fits a real device is chosen once by itself.
- **Step 3:** **Test all**. A 2930F (and the modem) waits for its console setup first. The
  console setup opens **inside the wizard** (Open console setup) and **Back to Bench check**
  returns.
- **Step 4:** each card has **Check and run…**: the check changes nothing, then one
  confirmation **Approve and run**. **Start all ready** starts every device that can start
  (switch B waits until A is staged). Staging alone: when approving a firmware plan you made,
  tick **I am staging alone** (the second-approver rule is off for that approval only and
  back on at once, both in the audit log). A switch that is off can be turned on right there
  ("Turn real-device changes on…"), with the same confirmation as in Settings.
- **Step 5:** the Finish checklist also checks that "A second person approves firmware
  plans" is back on (**Put it back on**).

## What is new in v97: what the Flexi BBU offers (D-130)
Read-only: nothing is changed on the BBU, so the staged unit can be used.
1. The BBU on its LMP cable, this PC at 192.168.255.126/24 on that adapter.
2. Its device page → **⋯** → **Find its management services…** → **Read its services**.
   UNDM opens a connection to SSH (22), the portal (443) and NETCONF (830) and reads only
   what each presents by itself.
3. If **NETCONF over SSH** answers: choose the BBU's login (the one used in WebEM, added on
   the system's Logins tab) → **Read its NETCONF capabilities**. One login attempt; nothing is
   sent after it.
4. **Copy the result** and send it (it contains no password). It answers Q-66.

## What is new in v122: the modem's file over SSH at its network address (D-156)
1. Run the updater; restart the backend (no database change).
2. This PC on a port of the BFW; the modem's device page → **⋯** → **Load a new
   configuration…** → its file → **Where it runs: Network address first** (over SSH). Plans on
   production devices must be on (Settings → Safety).
3. UNDM checks the file first. If one of its interfaces gets another address in the network of
   the address UNDM reaches the modem at, the plan is refused before anything is sent: load that
   file with **Console cable only** instead.
4. The run sends the file's lines one at a time, then `admin save`, then logs in again and
   checks the system name and that nothing is unsaved (about a minute on the console).
5. Please send the plan's events, whether it passes or stops (Q-74).

## The 2930F at its network address: what UNDM needs first (Q-75)
The firmware and file over SFTP are not built yet: HPE's page with the switch's SFTP paths could
not be read from here. Either paste HPE's "Using SCP and SFTP" section (2930F Management and
Configuration Guide), or, on a staged switch, list them (this reads only):
```
sftp <its login>@<its network address>
ls /
ls /os
ls /cfg
bye
```
Send what it prints (names only; no passwords are shown).

## The FortiGate at its network address: license, firmware and files with what is built
Nothing new is built for this: the plans that already exist run at the FortiGate's network
address (Where it runs: Network address first). The FortiGate fetches each file from this PC
over TFTP, as on the bench. This PC is on a port of the FortiGate itself (it is the BFW), not
on its mgmt port.
1. Settings → Safety: Real-device changes and **Plans on production devices** on; for the
   firmware also Real-device firmware. At its network address the FortiGate counts as a
   production device.
2. **License first** (it changes no address): its menu **⋯ → Load license…** → the file →
   Where it runs: **Network address first**. The unit fetches the file and restarts; UNDM waits
   until it answers again. Send the plan's events.
3. **Firmware**: Firmware → Make an upgrade plan → the approved image, the FortiGate → **Network
   address first**. The unit fetches the image, installs it and restarts by itself. Send the
   plan's events.
4. **A new configuration last**, only where the site may be cut off: its menu **⋯ → Load a new
   configuration…** → base and site files → **Network address first**. After the base restore
   only the mgmt port has an address (192.168.1.99): UNDM loses the FortiGate at its network
   address, and every device behind it, until the site file is back. If the plan stops after
   the base step, connect this PC to its mgmt port and make the plan again with **Bench address
   only**.
5. If the unit takes no file, the plan's message says whether a request reached this PC and
   what this PC's firewall and the BFW's files say (D-146, D-147). Send it. A transfer over SSH
   (SCP) is built only for a step that fails this way, and only after Fortinet's documentation
   for it has been read.

## Seen with v121 (14:05 UTC): the Black Box's configuration load through its web page works
The switch listed its files and took the file ("Upload successfully completed."). It restarted
with `reload cold`, and the check found its name and 190 of the file's 192 lines.

The two lines not shown are `ip http secure-server` and `ip http secure-redirect` (Q-73). To
check that they are on:
- open the switch's web page with `https://` and its address: if it opens, HTTPS is on;
- open it with `http://`: if the browser ends up on `https://`, the redirect is on.

Please send what you see.

## What is new in v121: the Black Box's session cookies read in full (D-155)
1. Run the updater; restart the backend (no database change).
2. Run the Black Box's **Load a new configuration…** at its network address again. v120 did not
   read the `+ 1` at the end of the page's cookie lines, so it made no cookie; UNDM now makes
   both, as the page does.
3. If it gets past the list, the switch is restarted (`reload cold`): run it where that is
   allowed, and send the plan's events.
4. If it stops at the list again, nothing is uploaded. Please send the message; it says which
   cookies UNDM sent.

## What is new in v120: the Black Box's session cookies made as its page makes them (D-154)
1. Run the updater; restart the backend (no database change).
2. Run the Black Box's **Load a new configuration…** at its network address again. Your search
   showed that the switch's start page makes its two cookies itself, in the browser; UNDM now
   makes them the same way.
3. If it gets past the list, the switch is restarted (`reload cold`): run it where that is
   allowed, and send the plan's events.
4. If it stops at the list again, nothing is uploaded. Please send the message; it says which
   cookies UNDM sent.

## What is new in v119: the Black Box web page's start page and its cookies (D-153)
1. Run the updater; restart the backend (no database change).
2. Run the Black Box's **Load a new configuration…** at its network address again. Your
   browser's request for the file list carried two cookies of the switch (`seid`, `sesslid`)
   that UNDM did not have. UNDM now opens the switch's start page first, as your browser does,
   and sends back any cookie the switch gives it.
3. If it stops at the list again, nothing is uploaded; the message now says which cookies the
   switch gave UNDM ("it gave UNDM no cookie …"). Please send it. Then, in the browser on the
   switch's page: F12 → **Sources** → press **Ctrl+Shift+F** → type `sesslid` → Enter, and send
   a screenshot of the lines it finds (black out the switch's address). It shows whether a
   script of the page makes that cookie.
4. If it gets past the list, the switch is restarted (`reload cold`): run it where that is
   allowed, and send the plan's events.

## What is new in v118: the Black Box web page opened first, as a browser does (D-152)
1. Run the updater; restart the backend (no database change).
2. Run the Black Box's **Load a new configuration…** at its network address again. v117 was
   sent to the switch's start page (302 → /); UNDM now opens the Upload Configuration page
   first and names it in each request, as your browser does.
3. If it stops at the list again, nothing is uploaded; the message now says it in words.
   Please send it, and the browser's **Request Headers** of the `icfg_conf_get_file_list`
   line (F12 → Network → F5 → that line → Headers; black out the values of `Authorization`
   and `Cookie`).
4. If it gets past the list, the switch is restarted (`reload cold`): run it where that is
   allowed, and send the plan's events.

## What is new in v117: the Black Box web page asked as its own pages ask it (D-151)
1. Run the updater; restart the backend (no database change). Refresh the browser.
2. Run the Black Box's **Load a new configuration…** at its network address again. The first
   try (v116) stopped at the switch's file list with a redirect (302); nothing was changed.
   UNDM now asks as the switch's own page does and follows a redirect on the switch.
3. If it still stops there, the message now says where the switch sent it ("302 → /…"):
   please send it. It stops before anything is uploaded.
4. If it gets past the file list, the switch is restarted (`reload cold`): run it where that is
   allowed, and send the plan's events.

## What is new in v116: the Black Box through its web page at its network address (D-150)
1. Run the updater; restart the backend (no database change). Refresh the browser.
2. At its **network address** (Where it runs: Network address first), a Black Box plan now
   sends the firmware or the file through the switch's **web page**, as you did by hand, with
   its login. At the bench address it still uses TFTP.
3. **Firmware:** Firmware → Make an upgrade plan → the Tetra switch, Where it runs: Network
   address first. The switch writes the image and **restarts by itself**; UNDM waits, then
   checks `show version`. "Also write the approved version into the backup slot" uploads a
   second time (a second restart).
4. **A new configuration:** its menu → Load a new configuration… → the file. UNDM puts it into
   the switch's startup configuration through the web page, then restarts it (`reload cold`)
   and checks its name and the file's lines.
5. The first upload keeps the switch's web certificate (shown in the audit). If the unit is
   replaced later, use **Forget its web certificate…** on its menu.
6. This is the first time UNDM itself uses the web page: please send the plan's events (the
   switch's answer to the upload is shown as "switch (web page): …").

## What is new in v115: the checks appear before the plan says Failed (D-149)
1. Run the updater; restart the backend (no database change). Refresh the browser.
2. A load at a network address whose file request does not arrive now shows "checking why: …"
   (up to a minute while UNDM reads this PC's firewall), then "Checked this PC: …", "Checked the
   BFW's files: …" and perhaps "Checked both: …", on the device's row, before **Failed**.
3. Please send those lines. In v114 they were added after the page stopped refreshing: reload a
   v114 plan's page to see them at the end of its log.
4. **Record how the Black Box's web page uploads** (Q-72), so UNDM can do it itself in a plan.
   UNDM uses only what the recording shows; it guesses nothing. Black out the values of
   `Authorization`, `Cookie`, any password and the switch's addresses before sending; keep the
   names readable.

   **A. Without uploading (no restart):**
   1. On any page of the switch: F12 → **Network** → tick **Keep log** (older versions: Preserve
      log) → reload the page (F5).
   2. Click the first request (the page itself, or `top.css`) → **Headers** → screenshot
      **Request Headers**: black out the value after `Authorization:` or `Cookie:`, keep the
      word. This shows how the login is carried.
   3. Open the firmware upgrade page in the switch's menu; right-click its **Choose file**
      button → **Inspect**.
   4. In **Elements**, screenshot the surrounding `<form …>` with its `action`, `method`,
      `enctype` and every `<input …>` (names), up to `</form>`.
   5. If the switch has a configuration upload page, do the same there.

   **B. With an upload** (only where a restart is allowed): tick **Keep log** and clear the list
   *before* the upload; afterwards screenshot the **Headers** and **Payload** of the request
   that carried the file, and of one request the page repeats while "Firmware update in
   progress" is shown.

## What is new in v114: file loads wait longer, the checks on the device's row (D-148)
1. Run the updater; restart the backend (no database change). Refresh the browser.
2. A Black Box file load now waits up to 60 s for the switch's request (it stopped after 20 s
   while the switch was still "Loading").
3. If the request still does not arrive, the device's row in the plan shows the two checks and,
   when neither finds the cause, a third line with a command to run in the **BFW's SSH window
   while the next plan waits for the file**: it shows whether the switch's request reaches the
   BFW and whether it leaves towards this PC. It only watches; it changes nothing.
4. Please send: the plan's "Checked …" lines (or Troubleshoot → Check the way for file transfers
   → Copy), and the BFW's output of that command if you can run it. They answer Q-62 and Q-71.
5. Until the path through the BFW is open: **Where it runs: Bench address only**.

## What is new in v113: what drops a file request on the way (D-147)
1. Run the updater; restart the backend (no database change). Refresh the browser.
2. The Tetra switch's device page → **Troubleshoot** → **File transfers to this device** →
   **Check the way for file transfers**. It can take up to a minute (it reads this PC's
   firewall). Two answers:
   - **This PC**: which adapter and network profile (Public / Private / Domain) lead to the
     switch, and whether a firewall rule lets UDP 69 in for UNDM. If not, a command to copy:
     run it in PowerShell **as administrator** only if your IT allows; UNDM never runs it.
   - **The BFW's files**: whether a policy in the BFW's files UNDM holds lets the switch's network
     start TFTP towards this PC, and whether it translates the address (`nat enable`). This is
     the file, not the BFW's running configuration: check it on the BFW if in doubt.
3. **Copy** the result and send it: it answers Q-62 and Q-71.
4. A plan at a network address whose device never asks for its file now adds the same two
   answers to its events by itself.
5. To fill the backup bank meanwhile: the firmware plan with **Where it runs: Bench address
   only** (v112).

## What is new in v112: why a file was not fetched, and where a plan runs (D-146)
1. Run the updater. It has a **database change**: in `backend`, run
   `.venv\Scripts\alembic upgrade head`, then restart the backend. Refresh the browser.
2. **The Tetra switch's backup bank** (the case of 2026-12-02): Firmware → Make an upgrade plan → the
   approved image, the switch, **Also write the approved version into the backup slot**,
   **Where it runs: Bench address only** (connect this PC to its bench port) → Create upgrade
   plan. The preview says only the secondary is written and that **the switch restarts** to write
   it: plan it in a window where that is allowed. Approve and run. Afterwards `show version` on
   the switch shows the same version as Active and Alternate Image.
3. Run at its network address instead (Network address first), the plan's message now says
   either that a request came from another address (the BFW translates it: run it on the bench)
   or that no request reached this PC (check this PC's firewall for UDP 69 on the adapter towards
   the BFW, and the BFW's policy for UDP 69 from the switch to this PC). It also says what the
   switch printed. A secondary write that changed nothing ends **Failed**, not Needs attention.
4. The same choice is on New plan, Load a new configuration and Load license when the device has
   a network address. The plan page says where each device was reached.
5. Please send the message of a run at a network address: it answers Q-62.

## What is new in v111: a shorter device menu that fits (D-145)
1. Run the updater; refresh the browser (no backend change, no restart needed).
2. On the system page, open the ⋯ menu of the last device in the list: it opens where it fits
   (upward if needed) and scrolls inside itself; Delete… is reachable.
3. The copy items, Wait until it answers, Files and compare and Device log are gone from the
   menu: copy the addresses on the device page (Overview, the button next to each address);
   Files and Log are tabs of the device page.

## What is new in v110: a new configuration on a staged device (D-144)
1. Run the updater; restart the backend (no database change). Refresh the browser.
2. A staged FortiGate's menu (⋯) → **Load a new configuration…**: the notes say what happens
   (base restore, restart, then the site file). Its base and site files are chosen (or Generate
   them), the login after loading is filled in from Settings → Logins. With a network address,
   the **On a live site** box says which address UNDM uses and which setting it needs.
   **Make the plan** → staging page → **Approve and run**. The system stays finished.
3. The Black Box, a 2930F, the modem: the same menu item, one file. The 2930F shows its untested
   TFTP caution; the modem says to connect its console cable.
4. The BBU: **Load a new SCF…** → download it → load it in the portal → write what the portal
   reported and shows → **Record the new SCF**.
5. **Stage it in Stage a system…** is still there for a new unit.

## What is new in v109: the BBU's SCF to take to its portal (D-143)
1. Run the updater; refresh the browser (no backend change, no restart needed).
2. Stage a system → step 1: the BBU's card has **Download the SCF** once its file is made.
3. Step 4: the BBU's card starts with **For the portal**: **Download the software package** and
   **Download the SCF**, before any step is recorded.
4. The BBU's menu (⋯) → **Download its SCF**; its Files tab downloads the same file. The file has
   the SCF's own name and is the same as the one in step 2's zip.

## What is new in v108: always a next step (D-142)
1. Run the updater; restart the backend (no database change). Refresh the browser.
2. **Settings → Safety** → **Production devices**: Log in to production devices and Plans on
   production devices, each on or off, with the line to add to backend\.env and a Copy button.
   The In the network tab and Troubleshoot now link there.
3. Open a staging plan: **Back to Stage a system** at the top; when it succeeded, **Next: the
   report**; when it did not, **Make a new plan**.
4. Home: **Waiting for you** opens the waiting plans; a staging step opens its staging plan.
5. A device menu → **Restart…** on a real device with Real-device changes off: the dialog shows
   the switch and its turn-on; the button says why it is grey.

## What is new in v107: one way and one word (D-141)
1. Run the updater; restart the backend (no database change). Refresh the browser.
2. Open a plan waiting for approval (Plans, or a staging plan): one button, **Approve and run…**,
   with the same dialog as Stage a system. With real-device changes off, its **Approve and run**
   is grey and says to turn the switch on (the turn-on is right above it).
3. Any grey button now says what is missing underneath it.
4. A 2930F's menu (⋯): **Console setup** and **Make its plan in Stage a system…** open the wizard;
   **Ping and traceroute…** is one item.
5. **Add device** → Aruba 2930F: the **Role** list has BH-DMZ switch and LTE switch, and the
   bench address and default login are filled in. The zone field's neighbour is now **B number**.

## What is new in v106: step 1 makes the files (D-140)
1. Run the updater; refresh the browser (no database change, no restart needed).
2. Stage a system → your system → step 1: the cards say **BH-DMZ switch**, **LTE switch**, **Tetra
   switch**, **BFW**. Check that the BH-DMZ switch is in the OOBM port 2 card; if not, choose it
   in **Which device** (the other 2930F moves to the other card).
3. Each card has **Its file**: **Generate from the team's template** (zone and B number at the top
   of the step) or **Import a file…**. Generate the modem's and the BBU's files there; step 2
   shows them chosen.

## What is new in v105: no dead ends (D-139)
1. Run the updater; restart the backend (no database change). Refresh the browser.
2. **New plan** → your system → tick the modem: its row offers **Generate from the team's
   template (zone N, B number)** and **Import a file…**. Generate; the file is chosen. The grey
   **Check and preview** says what is still missing (a file, a login after loading, the safety
   switch, a setting with a link to where it is set).
3. The **BBU** cannot be ticked there (staged by hand) and says so. Its device page → **Files**:
   Generate (its SCF) and Import; there is no Intended settings tab for the team's devices.
4. Device menu → **Test connection** on a device without its login, or that does not answer:
   the message is red and says what to do.
5. Send a screenshot of anything that still leaves you asking what to do.

## What is new in v103: the modem's SSH window (D-137)
1. Run the updater; restart the backend (no database change).
2. The modem → **SSH**: the window should ask for the password (the modem offers only the
   older `ssh-rsa` host key, which its window now allows). Log in, then `logout`.
3. If it stops at another "no matching …" line, send a screenshot of the window.

## What is new in v102: the SSH window says why (D-136)
1. Run the updater; restart the backend (no database change).
2. The modem's device menu → **Open SSH window** (or **SSH** on the In the network tab):
   - if UNDM says *Nothing answers on port 22 at …*: the modem's SSH is not reachable there
     (route through the BFW, or SSH off on that interface). Send the message.
   - else the window opens; if the session ends, the window stays with ssh's last lines and
     "… ended (exit code N)". Send a screenshot of it.
3. Also send the modem's **Test connection** result (UNDM's own SSH client).

## What is new in v101: both addresses, no move (D-135)
UNDM reaches every device at its network address (through the BFW) **and** at its bench
address: it tries the network address first and uses the one that answers. There is no **Move
to the network** any more; the steps of v95 below stay, without steps 5's Move and 10.

1. **Update and upgrade the database** (`alembic upgrade head`; the updater prints it). A system
   that had been moved to the network gets its real devices back as lab devices. Restart the
   backend.
2. **On the bench** (as now): the In the network tab shows both addresses of each device and
   "UNDM uses" the bench address (a network address is not tried while this PC is not in a
   network of the BFW; the tab says why). Plans, console setup and guided steps work as before.
3. **This PC on a port of the BFW**, with an address in that port's network. **Check all from
   this PC**: each device shows a *Network* and a *Bench* line. Send a screenshot.
4. **Test connection** on each device (device menu): the message names where it answered
   (Network/Bench in the device log). `UNDM_ALLOW_PRODUCTION_READ_ONLY=true` stays in
   `backend\.env`: at a network address the device counts as production. Without it UNDM uses
   the bench address, or says the setting is needed when only the network address answers.
5. Changes at a network address also need `UNDM_ALLOW_PRODUCTION_DEPLOYMENTS=true` and
   Real-device changes; without them a plan runs at the bench address. Leave that setting off
   for now: nothing in this run changes a device.

## What is new in v95: after staging, in the network (D-125 to D-128)
Nothing about staging changed. Every step below only **reads** devices; none changes them.

1. **Update and upgrade the database** (the updater prints the command: `alembic upgrade
   head`). Restart the backend.
2. **Network addresses.** System page → **In the network** tab. UNDM fills in by itself each
   address a device's file leaves no doubt about (since v100, D-134) and lists them: check them.
   For the others, **Choose…** lists the addresses its file gives it (file and line). Check it is the address the device has on site; else type it.
   The modem's address may be in its boot options, not its file: type it if it is missing.
   Note what the **Limits in its file** column says about this PC (send it if a device says
   "This PC is outside them").
3. **The BFW**: the FortiGate is chosen by itself (the system's only firewall).
4. **UNDM's own logins in the network.** At their network addresses the devices count as *production* (since v101, D-135). To let UNDM
   test and read them, add `UNDM_ALLOW_PRODUCTION_READ_ONLY=true` to `backend\.env` and
   restart the backend (the tab shows the line to copy). Without it, only ping/traceroute
   from this PC and the SSH and console windows work, which is fine for a first look.
5. **Cable**: this PC into a port of the BFW (not the bench switch). Since v101 there is no move:
   UNDM uses the network addresses once they answer. If the PC cannot reach a device, the tab shows a `route add …`
   command: an administrator can run it in a Windows command prompt (it lasts until the PC
   restarts). Send whether it was needed (Q-62: does the BFW translate addresses?).
6. **Check all from this PC**: every device should show its replies and "port open". Then
   **Check all from the BFW** (needs step 4): send the result and the device log of the BFW.
7. **The modem over SSH** (Q-61): device menu → **Test connection**, then **Read
   information**. Send whether it logged in, and which address answered.
8. **Troubleshoot tab** on one device: **Ping** and **Traceroute** from this PC, then from the
   BFW. Open **Technical details** and send each output (Q-59, Q-64): UNDM has not seen these
   devices' answers yet and reads them tolerantly.
9. **Console window…** on each device type (device menu): the speed shown should open a
   working terminal (2930F 9600, FortiGate 9600, LIG1014A 115200, modem 115200). Send
   whether each one worked (Q-60 for the FortiGate).
10. (Before v101: Move back to the bench. Gone: the bench addresses are always used when they answer.)

## Before you start (once)
1. **UNDM v94 installed** (or later). Run the latest `undm_update_vNN.py` in the `undm`
   folder, then restart the backend.
2. **Settings → Safety**:
   - turn **Real-device changes** and **Firmware changes** on;
   - leave **A second person approves firmware plans** on: staging alone, tick **I am staging
     alone** when you approve (v94).
3. **Firmware** page: the approved images are there:
   - FortiGate 7.6.5
   - LIG1014A v00.01.01
   - 2930F WC.16.10.0025
4. **Stage a system → A new system**: give it a placeholder name. Then **Real devices on the
   bench**, and **Add it** for each of the four roles. Change an address on the device
   page if this bench differs.
5. **Settings → Logins** and **Settings → Certificate** (since v78, once for every system, D-105):
   - **Logins for all systems**: approved; black box factory (user `admin`, tick **No
     password**); aruba factory / 2930F current; FortiGate base; the tunnel key.
   - **Default logins per device**: FortiGate: approved, after loading FortiGate base,
     tunnel key; Black Box: black box factory, after loading approved; 2930F: approved, login
     it has now aruba factory; modem: the modem's approved login (user admin, v94).
   - **HTTPS certificate (Aruba 2930F)**: the team's answers.
6. **Wizard step 1**: **Add all missing devices** (or **Add it** per role) gives each new
   device its default login; for devices added before, press **Use the default logins**. A device that differs can get another login
   there.
7. **Wizard step 2** (files and firmware):
   - **FortiGate**: tick "New unit", choose 7.6.5, the base file, the site file and the
     tunnel key, and as login after loading **FortiGate base**.
   - **Black Box**: v00.01.01 (with "also the backup slot": both banks, since v81), the team file, and as login after loading **approved**.
   - **FortiGate license** (optional, since v81): choose the file if the project lead sent it; otherwise load it later from the FortiGate's menu (⋯ → Load license…).
   - **2930F**: WC.16.10.0025 (and "also the backup slot" if wanted), the team file, and as
     login after loading **approved**.
8. **Wizard step 3** (Bench check): cable as in the table below; give the PC
   192.168.1.50/24 and 192.0.2.50/24; close PuTTY; allow incoming UDP 69 on the PC.

## Files from the team's templates (since v82, D-111)
Once, in **Settings → Templates → Configuration templates**, import the team's
current files (one zone's file each; add the same file for a second zone to have it
checked) and the FortiGate base file. Then, for each system:
1. In wizard step 1, check the **Zone** (read from the system name): it saves by itself ("Saved").
2. In step 2, press **Generate the files for zone N**: the four devices get their files and
   they are chosen.
3. If the team's own files for that zone are already on the devices, press **Compare with
   the devices' files**: every line must be identical.
4. To keep the files or hand them on, press **Download the files for zone N**: one zip with
   the team's file names, byte for byte as the team writes them (a byte comparison such as
   `fc /b` shows no difference). Templates imported before v83 were kept with Unix line
   endings: import them once again to have the team's formatting.

## Nokia modem (7705 SAR-Hmc): first access (since v84, D-112, experimental)
For a modem straight from the factory, which refuses the default login. UNDM does what the
team does by hand on the console; it has not yet run on a modem, so read the transcript of
the first run and send it back.
1. In **Stage a system**, step 1, add the Nokia modem and choose **its login**: the approved
   login with user name `admin`. Its password becomes the modem's admin password (the modem
   refuses one it finds too simple).
2. Connect the console cable (115200). Close PuTTY.
3. Step 4, the modem's card: **Open console setup**. Choose the COM port, press
   **Run first access…**, type the device name, press **Run first access**.
4. **Then switch the modem off and on.** About 2.5 minutes later the modem asks for a key
   for 3 seconds; UNDM presses Enter, answers the boot menu (configuration file `none`,
   auto-discovery `no`, boot options file not written), waits for the start (2–3 minutes),
   logs in, sets the password and saves. While it runs, the dialog shows what UNDM sees
   (stage, time, bytes received, last line). The whole run takes up to about 15 minutes.
5. The result says "First access done" with the modem's own name, type and software.
   UNDM logs out at the end (the modem shows its login prompt again).
6. Its configuration is still pasted on the console by hand, then `admin save`.

If it stops:
- "Nothing arrived from the console": the modem was not switched off and on after Run, or
  the COM port or speed is wrong. Nothing was changed.
- "start-up text arrived, but … question …": send the transcript with its technical details
  (Copy sanitized transcript includes them). Nothing was changed.
- "started normally instead of asking to type sros": the key came too late. Nothing was
  changed; run again.
- "asked … where UNDM expected": the modem asked something UNDM has no answer for (a boot
  menu password, for example). Send the transcript.
- "asked again …" or "did not show it, so UNDM did not press Enter": the modem did not take
  a typed answer. Send the transcript with its technical details.
- After any stop in the boot menu the modem waits there: switch it off and on before the
  next run (press Run first).
- "refused the new admin password": choose a login with a longer, less simple password;
  switch the modem off and on, then run again.

## Nokia modem: its configuration file (since v90, D-116; passed on hardware 2026-11-26)
After the first access, with the console cable still on the same COM port:
1. Step 1: set the zone and system (B007) of the system; step 2: **Generate the files**
   gives the modem its configuration file (its password comes from the modem's login).
2. Step 4, the modem's card: **Check and run…** (it logs in over the console and reads the
   configuration; nothing changes), then **Approve and run**. The lines go one at a
   time; about 1–2 minutes.
3. Success: "N line(s) accepted", "saved ('admin save': Completed.)", then "logged in again
   with its login; system name …; nothing unsaved". The card shows **Staged**.
4. If it stops: the event names the file line and the modem's words; nothing was saved.
   Switch the modem off and on (it starts with its saved configuration), then send the
   plan's events (Bench log) and make a new plan once the line is understood.
- "No login prompt from the modem on COMx": the cable is on another port (Edit on the device
  page), or the modem is still starting (about 3 minutes after power-on).
- "COMx is in use by another console session": close Console setup or wait for the other
  plan, then try again.
- A modem that already had its first access is left alone ("already done" or "refused").

## The modem's file and the BBU's SCF (since v88, D-114)
Once, in **Settings → Templates**:
1. **Configuration templates → LTE modem → Import…**: one system's modem file. Add another
   system's and zone's file as the check; it should say "byte for byte".
2. **Flexi BBU site configuration file (SCF) → Import…**: one system's SCF, with another
   system's as the check. A line written by hand (a site label) is shown: press **Keep it
   anyway** if it differs on purpose.
3. **PCI table → Import the table…**: the team's PCI workbook.

For each system:
1. In wizard step 1, check the **System** (read from the name, e.g. B007) next to the zone.
   The PCIs of its cells are shown; it saves by itself.
2. Choose the modem's login (step 1).
3. In step 2, press **Download the files for zone N · B…**. The zip holds every team file
   for the system, with the modem's file (its password from the modem's login) and the
   BBU's SCF (its name stamped with the time).

## Cabling (all four at once)
One small switch, connected to nothing else, one cable per device (two would make a loop):

| Device | Cable to the small switch | Address now | After its file |
|---|---|---|---|
| PC | wired port | 192.168.1.50/24 and 192.0.2.50/24 on the same adapter | same |
| FortiGate 101F | MGMT port | 192.168.1.99 | same (the base file keeps it) |
| Black Box LIG1014A | port 1/3 (the file keeps management on that port only) | 192.0.2.1 | same |
| 2930F A | port 2, plugged in after its console setup | 192.168.1.1 | same |
| 2930F B | port 3, plugged in after its console setup | 192.168.1.2 (temporary) | **192.168.1.1** |

The USB console cable goes from the PC to a 2930F's console port for its console setup; one
cable is enough, moved from A to B. **Keep every network cable out of a 2930F until its
console setup has succeeded**, then plug its port into the small switch:
- a new unit's VLAN 1 takes an address by DHCP from the bench network if a cable is in, and
  the switch then refuses the setup's address in the same network ("an overlapping network
  … already exists", bench 2026-11-27). UNDM stops before saving; to recover, unplug every
  network cable, switch it off and on, and run the console setup again;
- a preconfigured unit may still use an address another device has.

A console that sends nothing at all usually means the switch has not finished starting
(2 to 3 minutes after power-on): wait and run the console setup again.

**Both 2930F end at 192.168.1.1.** Once B's file loads, A and B would share the address. B's
plan has a step "Make room". Since v79 (D-107, experimental) it switches off A's management
port (port 2) in A's running configuration only, nothing saved, and checks that 192.168.1.1
goes quiet. A answers again after its next power-on. **Switch A off and on before it
leaves the bench.** **Do not save A's configuration (`write memory`) before that power cycle**, also
not for a password: saved, port 2 stays off at every start (bench 2026-11-30). If that happened:
on A's console `configure`, `interface 2 enable`, `write memory` (D-133). Stage A first, then run B's plan; no cable to unplug.

The spare addresses of v68–v78 could not work (2026-11-26):
- the 2930F refuses a second address in its own network;
- its team file accepts management only from 192.168.1.0/24 (`ip authorized-managers`).

If the step stops, it says whether A was left as it was. Otherwise switch A off and on.
Either way, unplug A from the small switch as before and make a new plan for B: the step
finds nothing at 192.168.1.1 and moves nothing. A device UNDM cannot take off its address
(or a step that is absent) still means: unplug A before B's plan; the v61 check stops B's
file step otherwise.

## Order of the run (wizard step 4)

### 1. Black Box LIG1014A: firmware, then the team file
Expected:
- Firmware: the switch fetches the image (about 5.5 MB) and restarts by itself about 4–5
  minutes after the command. It answers again after about 30 s, with the same MAC address,
  running v00.01.01.
- Team file: "Import Done!", `reload cold`, back after about 30 s. The login is now the
  approved one, the name is as in the file, and **192 of 192** lines are shown. This answers
  Q-44, which asked whether the two `ip http secure-…` lines survive the upgrade.

### 2. 2930F A, then unplug A, then 2930F B
Run A's plan to the end. When A shows **Staged**, unplug A from the small switch, then run B's
plan (its file moves B to A's address). The Black Box and the FortiGate can run alongside.
- **Console setup** (link on its card). For the preconfigured unit:
  - tick **erase first**;
  - choose its current login;
  - press **Read its name from the console** (it changes nothing), then tick "Yes, erase
    <name>". No name to type and no PuTTY (D-095).

  Expected: the erase, then a restart (about 1–2 minutes), "Press Enter twice", then the
  bootstrap. The log records the switch's own words for the erase confirmation (Q-37).
  If the switch keeps its old manager password through the erase (seen 2026-11-27), the setup
  gives it the approved one (`password manager`, asked twice) and says so (since v98, D-131).
- **Plan: firmware → team file.** Expected:
  - Firmware: the switch pulls the image, restarts, runs WC.16.10.0025.
  - File: certificate, load, restart. Back with the approved login on the file's
    address.

### 3. FortiGate 101F: first login → firmware → base → site (one staging plan)
- **Making the plan** reads the factory unit's first-login text and records it in the log.
  This is Q-41, never seen on hardware. If UNDM does not know a question, the step stops
  and the log shows the text: send it.
- **Firmware** (corrected procedure, D-063): "Please wait...", "Connect to tftp server…",
  `#` marks, then the restart. The log records the unit's last words before the restart
  (Q-39).
- **Base**: "Get file from TFTP server OK.", "File check OK.", restart, then the forced
  password change, answered by UNDM (as on 2026-11-24).
- **Site**: statement by statement; "Command fail … -61" on the first `end` is expected.
  Revisions are saved after each file.

## End of the run (wizard step 5, since v80, D-108)
The Report step has a checklist. UNDM ticks what it can see: every device staged, every
switch back at its own address, and the safety switches off (**Turn them off**). Switch
A, whose port Make room switched off: switch it off and on, unplugged from the bench switch
(B now uses 192.168.1.1), then press **It was switched off and on**. If the safety item says
"Fixed on in backend\.env", delete the lines `UNDM_ENABLE_REAL_DEVICE_WRITES` and
`UNDM_ENABLE_REAL_DEVICE_FIRMWARE` from `backend\.env` once and restart the backend. You tick the rest: license loaded or not needed, report saved, backups
downloaded, devices powered off and labelled. Then press **Finish staging**: the system
shows **Staged <date>** everywhere. A new plan on one of its devices reopens it.

## If a step stops
- **The plan says "Needs attention"**: check the device on its console. When it is right,
  open the plan and press **Mark as checked…**. Then make a new plan for that device; the
  run board offers "Make a new plan for this device…".
- **"The device refused the login"** when making or running a plan: the unit has another
  password than the login chosen for it in UNDM, usually because its file was loaded before.
  Choose the login the file sets as "Its login" (step 1) and make the plan again.
- **The device answers after its file but refuses the login** (2026-11-25, Black Box): the
  plan had no login after loading, so UNDM kept the factory login while the file had set the
  approved password. Since v66 the wizard requires it for a real Black Box and FortiGate. To
  recover: set the device's "Its login" to the login the file set (Test should connect), set
  "Login after loading" to it as well, and make a new plan; the firmware step is skipped
  (already running) and the file is loaded and checked again.
- **Console setup: "The switch rejected 'ip address …': … overlapping network … already
  exists"** (2026-11-25): VLAN 1 got an address by DHCP because a port of the switch was
  cabled to the bench network during the setup. Unplug every network cable from the switch,
  switch it off and on (nothing was saved), run the console setup again, and plug its
  management port in only after it.
- **Console setup: "This switch has no port …"** (2026-11-25): the port in "Management
  settings" is wrong. Since v76 it starts at the role's port (A: 2, B: 3); correct it and run
  again. Nothing was changed.
- **A new 2930F runs a newer release than the approved one** (seen: WC.16.11.0001): tick
  the approved downgrade option in its firmware step.
- **Any other stop**: send the bench log. Do not retry more than once before sending it.

## What this run answers
| Question | Answered by |
|---|---|
| Q-37 | The 2930F erase confirmation wording |
| Q-39 | The end of a FortiGate image fetch |
| Q-41 | The FortiGate first-login text |
| Q-44 | The Black Box `ip http` lines after the upgrade |

It is also the first hardware run of:
- the first login as a plan;
- the generic staging plan (four steps, one approval);
- the wizard as a whole.

## Nokia Flexi BBU: guided steps (since v93, D-117)
Done by hand in its portal; UNDM checks, hands out the files and records:
1. **Before.**
   - Upload the software package (the ZIP WebEM takes) once on the Firmware page (platform
     "Nokia Flexi BBU (SBTS)"). Type a checksum only if Nokia publishes one for this ZIP;
     otherwise leave it empty, then **Approve without checksum…** with a reason naming where
     the file came from and its SHA-256 from `certutil -hashfile <zip> SHA256` (D-062).
   - Import the SCF template and the PCI table (Settings → Templates).
2. **Step 1.** Add the BBU (no login). **Step 2.** Generate (it gets its SCF) and choose the
   software package.
3. **Cabling.** The LMP cable goes to the PC (or the small switch). Add 192.168.255.126/24 to
   that adapter. Step 3 Test checks port 443.
4. **Step 4, the BBU's card.**
   - **Open its portal**, then **Check now**.
   - For the software and the SCF: use UNDM's download, do it in the portal, write where and
     what it showed, then **Done**.
   - Last, note the state the portal shows.
5. **Undo** clears a step and those after it, if one was recorded by mistake.
