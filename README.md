# Secondary Mumble for Alliance Auth

Adds a Mumble card to the Alliance Auth 5 and 6 **Services** page for each additional server you configure. Members use their existing Auth Mumble username and password. Each card offers **Connect**, a password-free `mumble://` link, and copy controls for the address, port, and username. The cards link to the built-in activation and password controls.

The `0.4.0a1` integration build was tested on Python 3.14 with Auth 5.6.0 and 5.7.1 (Django 5.2) and Auth 6.0.0a2 (Django 6.1). Auth 6.0.0a2 requires Python 3.12–3.15. Upgrading from `0.3.0` keeps the existing server records and group assignments. This build adds no plug-in migrations.

## Install and configure

1. Keep the built-in Mumble app and its `MUMBLE_URL` in place. Install the [Mumble extra](https://allianceauth.readthedocs.io/en/latest/features/services/mumble.html#alliance-auth-dependencies) in the authenticator environment at the exact Auth version you use, for example `allianceauth[mumble]==6.0.0a2` for the AA 6 integration test. The web process can render cards without Ice.

   With Auth and its dependencies already installed, install the plug-in in the Auth virtual environment. For a reproducible install, replace `codex/aa-v6-integration` with the full commit SHA you tested.

   ```sh
   python -m pip install --no-deps "aa-mumble-secondary @ git+https://github.com/Redone0001/aa-mumble-secondary.git@codex/aa-v6-integration"
   ```

   For a Docker deployment, include the package in the custom Auth image used by your deployment and rebuild that image.
2. Add the app after the built-in Mumble app in `myauth/settings/local.py`.

   ```python
   INSTALLED_APPS += ["aa_mumble_secondary"]
   ```
3. Run the migration and collect static files from the Auth project directory. Restart the Auth web process or recreate its container.

   ```sh
   python manage.py migrate
   python manage.py check
   python manage.py collectstatic --noinput
   ```
4. Create or reuse a Mumble authenticator record for each additional server. See [Configure the second Mumble server](#configure-the-second-mumble-server). Open **Django Admin → Secondary Mumble → Secondary servers** and add one entry per additional server. Select its existing Mumble authenticator record by ID and name. Each Auth record can be linked to one entry. Enter the card's display name and public hostname, IP address, or credential-free Mumble URL. For example, enter `mumble://1.1.1.1:64738/` for the endpoint `1.1.1.1:64738`. The **Port** field overrides the URL port. The default is `64738`.
5. On each entry, keep **Restrict to groups** checked and choose the **Allowed groups** for that server. A member can see the card and log in when they have `mumble.access_mumble`, belong to at least one selected group, and the respective control is enabled. An empty selection denies access with the restriction enabled. Clear **Restrict to groups** to use `mumble.access_mumble` alone.

| Auth Mumble record ID | Services card | Groups |
| --- | --- | --- |
| `1` | Built-in Mumble | Existing stock permissions |
| `2` | XYZ | Groups 1, 2, or 3 |
| `3` | ABC | Groups 1, 4, or 6 |

In this example, a member of Group 1 can use both additional servers. Groups 2 and 3 allow XYZ, and Groups 4 and 6 allow ABC.

The migration preserves an existing Admin entry with its settings and groups. If you still use the original `MUMBLE_SECONDARY_*` settings, copy them into the first Admin entry before removing them. The legacy settings supply a card only while there are no Admin entries.

## Configure the second Mumble server

1. If the second server already has a working Auth authenticator record, reuse its Ice settings and skip to the Admin check below. For a new Mumble daemon on the same host as Auth, configure these entries in its `mumble-server.ini`, above the `[Ice]` section.

   ```ini
   port=64738
   ice="tcp -h 127.0.0.1 -p 6502"
   icesecretwrite=REPLACE_WITH_A_RANDOM_SECRET
   ```

   Allow member traffic to the voice port over TCP and UDP. Use different listen ports and a separate database path if both Mumble daemons share a host and bind address. If Auth and Mumble run on separate hosts, bind Ice to a private address reachable by Auth and restrict it to that connection. Mumble also needs to reach the authenticator's Ice callback on the Auth host. Restart the second Mumble daemon after changing its configuration. [Mumble Ice setup](https://www.mumble.info/documentation/mumble-server/scripting/ice/server-setup/)
2. In **Django Admin → Mumble → Mumble Servers** (`/admin/mumble/mumbleserverserver/`), open the second server's Auth record and check the following.

   | Field | Value |
   | --- | --- |
   | **Host IP Address** | Mumble's Ice listener address, such as `127.0.0.1` for the same host. |
   | **Endpoint IP Address** | The Auth-side callback bind address that Mumble can reach. |
   | **Port** | Mumble's Ice port, normally `6502`. |
   | **ICE Secret** | The value of the second server's `icesecretwrite`. |
   | **Slice** | The interface matching the second server's Mumble version. |
   | **Virtual Servers** | The actual Mumble virtual server ID. A single-server Mumble 1.5 instance commonly uses `1`, and 1.6 commonly uses `0`. Confirm the ID in the authenticator logs if unsure. |

   The Auth record ID is the number in the Django Admin record URL. Use that number in the plug-in and in Supervisor's `--server_id` argument. [Alliance Auth Mumble setup](https://allianceauth.readthedocs.io/en/latest/features/services/mumble.html#configuring-authenticator)
3. Link the record in **Secondary Mumble → Secondary servers**, enter the public Mumble address and port, and choose its allowed groups. Leave **Allow member logins** off until you have started the matching Supervisor program.

## Supervisor configuration

Keep the primary program on the stock command. Run one `mumble_secondary_authenticator` process per additional server and pass the Auth record ID selected on its Admin entry. If you change that selection, update the corresponding Supervisor command to match. Each record must point to one Mumble virtual server and contain its Ice write secret. The virtual server ID within Mumble is configured on the Auth record and can differ from the Auth record ID.

```ini
[program:authenticator]
command=/home/allianceserver/venv/auth/bin/python manage.py mumble_authenticator --server_id=1
directory=/home/allianceserver/myauth/
user=allianceserver
stdout_logfile=/home/allianceserver/myauth/log/authenticator.log
stderr_logfile=/home/allianceserver/myauth/log/authenticator.log
autostart=true
autorestart=true
startsecs=10
priority=996

[program:authenticator_2]
command=/home/allianceserver/venv/auth/bin/python manage.py mumble_secondary_authenticator --server_id=2
directory=/home/allianceserver/myauth/
user=allianceserver
stdout_logfile=/home/allianceserver/myauth/log/authenticator_2.log
redirect_stderr=true
autostart=true
autorestart=true
startsecs=10
priority=996

[program:authenticator_3]
command=/home/allianceserver/venv/auth/bin/python manage.py mumble_secondary_authenticator --server_id=3
directory=/home/allianceserver/myauth/
user=allianceserver
stdout_logfile=/home/allianceserver/myauth/log/authenticator_3.log
redirect_stderr=true
autostart=true
autorestart=true
startsecs=10
priority=996
```

Apply the changes to the additional standalone programs.

```sh
supervisorctl reread
supervisorctl update authenticator_2 authenticator_3
```

Run `update` only for the programs you configured. If they belong to an existing Supervisor group, add the new program names to its `programs` list and update the group instead.

Once an authenticator is running, enable **Show on Services** and **Allow member logins** on its corresponding entry in Django Admin.

The secondary command reuses the Alliance Auth Mumble authenticator and applies the Admin policy to direct logins. It sets `forceExternalAuth=true` on the selected Mumble virtual server, so Mumble requires the authenticator even when it is temporarily unavailable. The built-in Mumble `SuperUser` keeps its native recovery login while the secondary authenticator is running. [Mumble server configuration](https://github.com/mumble-voip/mumble/blob/master/auxiliary_files/mumble-server.ini)

## Show, hide, or close a server

- **Show on Services** controls visibility of that server's card. A hidden card can still accept direct logins while **Allow member logins** is enabled.
- **Allow member logins** controls new connections to that server, including clients that enter its address manually. When the card is visible and logins are disabled it displays **Logins disabled**. Existing connections continue until they disconnect or a Mumble admin removes them.
- With both options off, Auth hides that card and the corresponding authenticator rejects new member logins. Group and toggle changes apply on the next page load or login attempt.

Verify with accounts that have `mumble.access_mumble` and different group memberships. Check that the primary card is available to both and that each additional card and login follows its own group selection. Switch off **Allow member logins** for one record and verify that it rejects fresh connections while the other servers still accept their eligible members.

## Tests

Run the integration tests from the repository root. With `allianceauth[mumble]` installed, the suite exercises the stock Auth callback through an in-process Ice adapter. Without Ice, it checks the missing dependency message instead. Both configurations use SQLite and require no running Mumble server.

```sh
python -m django test tests --settings=tests.settings
```
