# Open House spike: runbook

Server side is done: LXC `openhouse` (447, 192.168.4.103), `/opt/openhouse/spike`,
systemd `openhouse-spike.service`, port 8780, public at `https://openhouse.marctew.com`
(tunnel exposes `/stream/*` and `/skill` only).

What's left is the Amazon/AWS side, then the tests.

> **Read `docs/mrps_reference.md` §10 first.** Amazon's docs (as far as we could reach them)
> say self-built music skills are "US English only" in places and list en-GB in others,
> and radio skills are partner-only. Step 3 below is the real test of that: if SMAPI
> rejects the en-GB music manifest, try en-US (see "If en-GB is refused").

---

## 0. One-time tooling

Node 22, `ask-cli` and AWS CLI v2 are already installed on the LXC. Run these as
`claude` (not root), from `/opt/openhouse`, so the configs land in one home directory.

AWS first. In the AWS console, create an IAM user with an access key (for a throwaway
spike, `AdministratorAccess` is the quick option; delete the user afterwards), then:

```bash
aws configure
```

Enter the key and secret, region `eu-west-1`, output `json`.

Then the Alexa developer login. The LXC has no browser, so:

```bash
ask configure --no-browser
```

It prints a URL. Open it on your PC, log in with the Amazon account your Echos are
registered to, and paste the code back. Answer "yes" to linking an AWS account and pick
the `default` profile you just made.

## 1. Lambda proxy (eu-west-1)

```bash
cd spike/lambda && zip -j ../../openhouse-proxy.zip handler.py && cd ../..
```

```bash
aws iam create-role --role-name openhouse-spike-lambda \
  --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
```

```bash
aws iam attach-role-policy --role-name openhouse-spike-lambda \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
```

Grab the secret from the LXC (`grep OPENHOUSE_SECRET /opt/openhouse/spike/.env`), then:

```bash
aws lambda create-function --region eu-west-1 --function-name openhouse-spike-proxy \
  --runtime python3.12 --handler handler.lambda_handler --timeout 6 --memory-size 128 \
  --role arn:aws:iam::<AWS_ACCOUNT_ID>:role/openhouse-spike-lambda \
  --zip-file fileb://openhouse-proxy.zip \
  --environment "Variables={UPSTREAM_URL=https://openhouse.marctew.com/skill,SECRET=<OPENHOUSE_SECRET>,SKILL_ID=}"
```

`SKILL_ID` stays empty until step 2 gives you the skill id; the handler skips the check
while it's empty.

## 2. Create the music skill

Edit `spike/skill/music/skill.json`: replace `<AWS_ACCOUNT_ID>` in both ARNs.

```bash
ask smapi create-skill-for-vendor --manifest "file:spike/skill/music/skill.json"
```

Note the `skillId`. Check it built:

```bash
ask smapi get-skill-status -s <SKILL_ID>
```

Allow Alexa to invoke the Lambda, with skill-id verification:

```bash
aws lambda add-permission --region eu-west-1 --function-name openhouse-spike-proxy \
  --statement-id alexa-music --action lambda:InvokeFunction \
  --principal alexa-connectedhome.amazon.com --event-source-token <SKILL_ID>
```

> Music skills are invoked by the `alexa-connectedhome.amazon.com` principal in the
> samples we found. If invocations don't arrive (CloudWatch shows nothing), add a second
> permission with `--principal alexa-appkit.amazon.com` and the same token.

Then set the id on the Lambda:

```bash
aws lambda update-function-configuration --region eu-west-1 --function-name openhouse-spike-proxy \
  --environment "Variables={UPSTREAM_URL=https://openhouse.marctew.com/skill,SECRET=<OPENHOUSE_SECRET>,SKILL_ID=<SKILL_ID>}"
```

## 3. Catalogue

```bash
ask smapi create-catalog --title "Open House playlists" --type AMAZON.MusicPlaylist --usage AlexaMusic.Catalog.MusicPlaylist
```

```bash
ask smapi upload-catalog -c <CATALOG_ID> -f spike/skill/music/catalog.json
```

```bash
ask smapi list-uploads-for-catalog -c <CATALOG_ID>
```

Wait for `SUCCEEDED` (if `FAILED`, `get-content-upload-by-id` gives a log URL; paste it to me).

```bash
ask smapi associate-catalog-with-skill -s <SKILL_ID> -c <CATALOG_ID>
```

If the playlist type is refused, repeat with `--type AMAZON.MusicGroup --usage
AlexaMusic.Catalog.MusicGroup` and `catalog_musicgroup_fallback.json`, and note it.

## 4. Enable it for testing

```bash
ask smapi set-skill-enablement -s <SKILL_ID> -g development
```

Then in the Alexa app: More → Skills & Games → Your Skills → Dev → Open House → Enable.
Catalogue ingestion can take a while before voice resolves; the server log will show
GetPlayableContent as soon as Alexa reaches us.

### If en-GB is refused

Copy `skill.json`, change every `en-GB` to `en-US`, `distributionCountries` to `["US"]`,
catalogue locales to `US`, and try again. An en-US skill won't help on UK Echos for the
real build, but it tells us whether the blocker is the locale or the account.

## 5. Radio fallback (only if the music skill can't do live/groups)

Same flow with `spike/skill/radio/skill.json`, catalogue type `AMAZON.BroadcastChannel` /
usage `AlexaMusic.Catalog.BroadcastChannel`, file `spike/skill/radio/catalog.json`.
Expect this to be refused (partner-only per docs). Record the error either way.

---

## Running the tests

On the LXC (`ssh openhouse`, `cd /opt/openhouse/spike`, `source ../.venv/bin/activate`):

| What | Command |
|---|---|
| Watch skill traffic | `tail -f logs/server.log` |
| Full JSON | `jq . logs/skill_requests.jsonl` |
| Stream fetches | `jq -c 'select(.event!="head") | {iso,event,path,ip,ua,seconds}' logs/connections.jsonl` |
| Who's connected now | `curl -s localhost:8780/control/status \| jq` |
| Change Initiate stream | `curl -s localhost:8780/control/initiate -d '{"path":"/stream/test.aac"}'` |
| Long duration variant | `curl -s localhost:8780/control/initiate -d '{"duration":"long"}'` |
| Silence (test D, live switch) | `curl -s localhost:8780/control/source -d '{"mode":"silence"}'` / `'{"mode":"audio"}'` |

Initiate defaults to **`/stream/test.mp3`, no duration**. MP3 is on Amazon's
documented format list and raw ADTS AAC isn't, so start with the one most likely to
work, then try `test.aac`, `test.m4a` and `live.m3u8` for the "AAC vs MP3" row.

alexapy: fill `AMAZON_*` in `.env`, then

```bash
python trigger.py devices
```

```bash
python trigger.py say --device "Kitchen Echo" "play music from open house on Downstairs"
```

```bash
python trigger.py timeit --device "Kitchen Echo" --runs 5 "play music from open house"
```

Phrasing: there's no invocation name on music skills, only the alias "open house".
Amazon's own example is "play X **from** <alias>"; try "on" too and record which works.

Results go in `logs/results.md`.

---

## As built (2026-12-09)

- **Locale:** en-GB music skills are refused for this developer account
  (`DENIED_FEATURE_ACCESS ... "Music" feature`). en-US is accepted. Test Echos must be
  set to English (United States).
- **Endpoint:** AWS Lambda `openhouse-spike-proxy`. The console rejects an HTTPS endpoint for
  music skills ("Please enter a valid ARN"), even though SMAPI accepted it. The Lambda
  (`lambda/handler.py`, deployed by `lambda/deploy.sh`) lives in eu-west-1 (default/EU) and
  us-east-1 (NA). It POSTs to `https://openhouse.marctew.com/skill` with `X-OpenHouse-Secret`
  and `User-Agent: OpenHouse-Lambda/1.0`, because Cloudflare 403s the default `Python-urllib` UA.
  Needs `aws configure` on the LXC (IAM user `openhouse-spike`).
- **Music skill:** `amzn1.ask.skill.fcafdd4a-3a47-47ee-8cd3-832b26e2ea27` (en-US,
  development, enabled). Manifest: `skill/music/skill.en-US.json`.
- **Catalogue:** `amzn1.ask-catalog.cat.301ba23c-c8ac-49af-b250-e66bc6c6d24e`
  (AMAZON.MusicPlaylist, `catalog.en-US.json`). It must be associated with the skill
  *before* uploading.
- **Steve:** an en-US locale was added to the Steve custom skill (an exact copy of
  en-GB), so Steve still works on US-English Echos. Backup in
  `/opt/openhouse/backups/steve-20261209-195107/` on the LXC.

### Custom-skill fallback ("Steve approach")

- **Skill:** `amzn1.ask.skill.ec223c3f-e19a-43b4-a824-e1c9180da271`, "Open House", en-GB + en-US,
  development, enabled. Files are in `skill/custom/`. AUDIO_PLAYER interface, direct HTTPS endpoint
  (custom skills accept one; no Lambda).
- **Invocation:** "house stream". "open" is a launch word, so "open house" was refused. Say
  "Alexa, open house stream", or from code: `trigger.py say --device X "open house stream"`.
- **Handling:** `custom_logic.py`. Launch/PlayIntent/Resume start AudioPlayer.Play on
  STATE["initiate_path"]. Pause/Stop/Cancel stop it. PlaybackFailed re-plays and
  PlaybackNearlyFinished re-enqueues, so it self-heals.
- **Verified:** a SMAPI simulation reached the server as `alexa-signed` LaunchRequest and got a Play directive.
