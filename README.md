# Go Deep Backend API

A Python / FastAPI mock recreation of the services the Go Deep APK expects.

## What's covered

| Family            | Replaces                                 | Prefix              |
| ----------------- | ---------------------------------------- | ------------------- |
| Auth              | Oculus Users.GetLoggedInUser + nonce     | `/auth`             |
| Users + Friends   | Oculus Users / Friends                   | `/users`            |
| Entitlements      | Oculus Entitlements.IsUserEntitled...    | `/entitlements`     |
| Leaderboards      | Oculus Leaderboards                      | `/leaderboards`     |
| Lobbies / Matchmake | Photon Fusion matchmaking lifecycle    | `/lobbies`          |
| Player data       | Game save blob + inventory + stats       | `/playerdata`       |
| VoicePatrol       | voicepatrol.dev reports + mutes          | `/voicepatrol`      |
| Bundles           | Addressables content catalog + download  | `/bundles`          |
| Telemetry         | Analytics ingest                         | `/telemetry`        |
| Health            | `GET /` and `GET /health`                | `/`                 |

Not wire-compatible with Photon's binary UDP protocol or Oculus Platform's native SDK — this
is a RESTful surface a modified client (or a translating sidecar) would hit.

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m godeep_api.main
```

Then open http://localhost:8080/docs for the Swagger UI.

## One-shot upload to GitHub

[`push-to-github.ps1`](push-to-github.ps1) creates a repo and uploads every file in this
folder in one run — no `git` or `gh` CLI needed, it talks to the GitHub REST API directly.

1. Create a token at https://github.com/settings/tokens/new — scope `repo`.
2. Run the script:

```powershell
cd C:\Users\katti\Downloads\gdrip\api
.\push-to-github.ps1
```

It prompts for your GitHub username, repo name, and the token (hidden input). When it
finishes it prints the repo URL plus a one-click Render Blueprint deploy link in the form
`https://render.com/deploy?repo=https://github.com/<you>/<repo>` — open that in a browser
and Render picks up `render.yaml` automatically.

You can skip the prompts with env vars or flags:

```powershell
$env:GITHUB_USER = "yourname"; $env:GITHUB_TOKEN = "ghp_..."
.\push-to-github.ps1 -Repo godeep-api -Visibility private
```

## Deploy to Render (what the script links to)

[`render.yaml`](render.yaml) is a Render Blueprint. Either open the deploy link the upload
script prints, or go to Render -> New -> Blueprint and point it at the repo. Either path
provisions one free web service with the service name `godeep-api-mock-execute-us-west-1`,
giving the URL:

```
https://godeep-api-mock-execute-us-west-1.onrender.com
```

That's exactly 54 bytes — the same length as the AWS URL embedded in the APK's
`global-metadata.dat`, so the string can be swapped in place without shifting any IL2CPP
offsets.

If that service name is taken on Render, rename it to any other **33-character** lowercase
subdomain (letters, digits, hyphens; no leading/trailing hyphen, must start with a letter)
and pass that name to the metadata patcher instead.

### Caveats on the free plan

- The filesystem is ephemeral — SQLite resets on every deploy and every cold start.
- The service spins down after 15 min idle; the first request after a cold start takes
  ~30–60 s. Pre-warm with `curl https://<your-service>.onrender.com/health` if needed.
- `GODEEP_JWT_SECRET` is auto-generated on first deploy; keep it stable (set it explicitly
  in Render's dashboard) if you want tokens to survive redeploys.

## Patching the APK to point at your service

The APK stores one backend URL as an interned C# string in
`global-metadata.dat`. The project ships
[`../patch_metadata.py`](../patch_metadata.py) to rewrite it in place:

```powershell
# Default: uses the subdomain from render.yaml
python ..\patch_metadata.py `
  "C:\Users\katti\Desktop\apktool\gd\assets\bin\Data\Managed\Metadata\global-metadata.dat"

# Custom subdomain (must be exactly 33 chars)
python ..\patch_metadata.py `
  "C:\Users\katti\Desktop\apktool\gd\assets\bin\Data\Managed\Metadata\global-metadata.dat" `
  my-custom-godeep-api-service-xyz1
```

The script:
- Verifies the source has exactly one occurrence of the AWS URL.
- Refuses any subdomain that isn't exactly 33 chars or breaks DNS rules.
- Writes a `.orig` backup next to the file the first time it runs.
- Preserves the file size byte-for-byte so all metadata offsets stay valid.

After patching, repack with `apktool b` and re-sign the APK.

## Env vars

| Var                      | Default                                 | Purpose                    |
| ------------------------ | --------------------------------------- | -------------------------- |
| `GODEEP_HOST`            | `0.0.0.0`                               | bind address               |
| `GODEEP_PORT`            | `8080`                                  | bind port                  |
| `GODEEP_DB_URL`          | `sqlite+aiosqlite:///./godeep.db`       | SQLAlchemy async URL       |
| `GODEEP_BUNDLES_DIR`     | `./bundles`                             | asset bundle folder        |
| `GODEEP_JWT_SECRET`      | random each boot                        | JWT signing key            |
| `GODEEP_TOKEN_TTL`       | `3600`                                  | token lifetime (seconds)   |
| `GODEEP_APP_ID`          | `com.TrassGames.GoDeep`                 | advertised app id          |
| `GODEEP_MIN_CLIENT`      | `0.0.2`                                 | advertised min client ver  |

## Example flow

```bash
# Register
curl -sX POST http://localhost:8080/auth/register \
  -H 'content-type: application/json' \
  -d '{"username":"alice","password":"hunter2","display_name":"Alice"}'
# -> {"access_token":"...", "expires_at":"...", "user_id":1}

TOKEN=...

# Entitlement check
curl -s http://localhost:8080/entitlements/me -H "authorization: Bearer $TOKEN"

# Matchmake into a lobby
curl -sX POST http://localhost:8080/lobbies/matchmake \
  -H "authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -d '{"region":"us","scene":"default","mode":"public"}'

# Submit a score
curl -sX POST http://localhost:8080/leaderboards/scores \
  -H "authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -d '{"board":"deepest_dig","score":4200}'

# Save game data
curl -sX PATCH http://localhost:8080/playerdata/me \
  -H "authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -d '{"inventory":{"pickaxe_gold":1,"torch":5}}'

# Pull asset bundle manifest (drop .bundle files into ./bundles)
curl -s http://localhost:8080/bundles/manifest -H "authorization: Bearer $TOKEN"
```

## Project layout

```
godeep_api/
  main.py              # FastAPI app factory + router wiring
  config.py            # Settings read from env
  db.py                # async SQLAlchemy engine / session
  models.py            # ORM tables
  schemas.py           # Pydantic request/response types
  security.py          # JWT + bcrypt helpers, current_user dep
  routers/
    auth.py            # /auth
    users.py           # /users
    entitlements.py    # /entitlements
    leaderboards.py    # /leaderboards
    lobbies.py         # /lobbies
    playerdata.py      # /playerdata
    voicepatrol.py     # /voicepatrol
    bundles.py         # /bundles
    telemetry.py       # /telemetry
```
