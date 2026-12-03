# Direct classroom access

Run this ingress alongside the classroom stack on the presenter laptop. It
terminates TLS for four connections on the selected classroom subnet. User App
HTTPS goes to the Web Service. Staff HTTPS and native Admin TCP go to the
dedicated Main Control listeners. The FMS snapshot uses its existing IF-03 TCP
listener.

| Classroom connection | Default TLS port | Loopback destination |
| --- | --- | --- |
| User App HTTPS | 9443 | Web Service 18085 |
| Staff sign-in and optional Admin Web HTTPS | 9444 | Main Control staff HTTP 18090 |
| Admin native TCP | 18489 | Main Control staff TCP 18089 |
| FMS IF-03 TCP | 18487 | Main Control FMS TCP 18087 |

## Presenter setup

1. Verify the classroom stack and its existing PostgreSQL mount and endpoint.
   Check `curl -fsS http://127.0.0.1:18085/api/health` for `UP` and
   `motionEnabled: false`. Start an existing stopped stack using
   `~/.local/state/amo-classroom/start-stack`.
2. Obtain a server certificate matching the chosen DNS name or Wi-Fi IP.
   With a private CA, give teammates the public CA PEM and its SHA-256
   fingerprint over a trusted channel. Keep the CA private key and the
   ingress PEM (server certificate chain and private key) on the presenter
   laptop, outside the repository. An IP certificate must include the IP in
   its subject alternative names and must be reissued if that address changes.
3. Run from the repository root using the approved Wi-Fi address and allowed
   classroom subnet. The four default ports are in the table above.

```bash
export AMO_LAN_BIND='<presenter-wifi-ip>'
export AMO_LAN_CIDR='<allowed-classroom-cidr>'
export AMO_LAN_TLS_PEM=/absolute/path/to/classroom-chain-and-key.pem
export AMO_LAN_UID="$(id -u)" AMO_LAN_GID="$(id -g)"
docker compose -f docker/classroom-lan.compose.yaml config -q
docker compose -f docker/classroom-lan.compose.yaml up -d
```

Stopping this ingress is independent of the classroom stack. Run
`docker compose -f docker/classroom-lan.compose.yaml down` with the same
configuration. Keep the former remote-access service running during transition
if it is still in use.

## Team laptop setup

Use the HTTPS origin supplied by the presenter. If there is no OAuth-approved
HTTPS hostname, run the Admin Web frontend locally from
`Server/WebServer/AmoWebService/frontend/admin` using Node.js 24 and npm.
Run `npm ci` once and keep the frontend terminal open.

```bash
export NODE_EXTRA_CA_CERTS=/absolute/path/to/classroom-ca.pem
export AMO_STAFF_API_URL='https://<presenter-wifi-ip>:9444'
npm run dev -- --port 5175 --strictPort
```

Configure the existing Google Web OAuth client to allow
`http://localhost:5175` for this workflow. Google excludes non-loopback IP
addresses from allowed JavaScript origins. The local frontend sends API
requests directly to the presenter over HTTPS. With an approved, trusted
HTTPS hostname, use that origin for both Web and API and skip the local
frontend. Register the exact browser origin with Google in either mode.

From the PyQt application directory, start each app in its own terminal
with the relevant settings. The following is the IP-only setup with the local browser development page.

```bash
export AMO_FMS_API='https://<presenter-wifi-ip>:9443'
export AMO_STAFF_SIGN_IN_URL=http://localhost:5175
export AMO_ADMIN_TCP_HOST=<presenter-wifi-ip>
export AMO_ADMIN_TCP_PORT=18489
export AMO_LAN_CA_FILE=/absolute/path/to/classroom-ca.pem
export AMO_FMS_TCP_PORT=18487
export AMO_SCENARIO_REVIEW=1
uv run --locked amo-fms
# In the other terminal, with the same environment:
uv run --locked amo-admin
```

The FMS obtains the IF-03 hostname from the API origin. Qt verifies the TLS
certificate before sending the staff bearer token. The local development defaults use plain TCP on IPv4 loopback. For an approved HTTPS staff hostname, set the staff sign-in origin to its port 9444 URL. Set `AMO_ADMIN_WEB_ENABLED=true` in the Main Control deployment to enable the management Web UI. The staff browser uses one session on its configured origin, with
independent connection approval for each PyQt app. Android uses a separate
passenger session. Build its debug APK with the User App origin on 9443, using `-PamoApiUrl=<HTTPS-origin>`
and, for a private CA, `-PamoLanCaFile=/absolute/path/to/classroom-ca.pem`.
The debug APK trusts that CA for the configured API host. For Google sign-in,
use a team-signed APK whose package and signing certificate SHA-1 are already
registered with the existing OAuth project, or register the team's authorized
debug signing certificates. Keep signing keys private.

Verify on a separate device on the same Wi-Fi. Check HTTPS health and browser
login, connect each native app using the same browser session, and confirm
the FMS vehicle list and the Admin operations view. On the Google Play AVD
or device, complete Google sign-in and open passenger history. Run the Taxi
review from one Admin window and compare the same request ID and applied
destination across the clients. Check motion remains disabled. Report these
results independently.


## Google sign-in data in Amo DB

On first passenger sign-in, Main Control stores the normalized email and
Google display name in `amo_accounts` and creates a linked passenger profile
in `users`. The account row includes its ID, role, status, creation time and
profile ID. The profile starts with the email as contact information. The
provider issuer and stable Google subject are stored with the account ID in
`amo_provider_links`.

A separately approved staff account stores its own role and status and
references the original passenger account when it shares that Google
identity. AMO session rows store the session ID, account ID, expiry and
revocation time. Desktop handoff stores a short-lived code digest, challenge,
callback port, source session and account identifiers, and expiry. Google
passwords, Google ID tokens, and Google profile photos are not persisted by
this flow. First-time Google accounts have no AMO password hash.
