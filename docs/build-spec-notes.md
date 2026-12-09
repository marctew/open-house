# Notes for the Open House build spec

Things decided or learned during the spike that the build spec needs to pick up.

## Spotify Connect input (librespot)

- Sarah (Samsung/Android) mostly uses Spotify. Android has no native AirPlay sender and a
  DIY Google Cast receiver won't be discoverable by Spotify/YouTube (Cast needs Google
  certification), so **Spotify Connect is the household-wide input**. It works the same
  from iPhone and Android.
- Use **librespot** with `--backend pipe` (s16le, 44.1 kHz, stereo). That's the exact
  PCM format the spike's `audio.Hub` already uses, so a librespot process can feed a hub
  directly.
- Run one librespot instance per Open House target/group, each advertising its own
  Connect device name (e.g. "Open House – Downstairs").
- Spotify Premium is needed for the person casting (as for any Connect speaker).
- Nice-to-have: map Spotify volume/pause events (librespot `--onevent`) to Alexa group
  volume/stop via alexapy.
- Keep AirPlay for Apple devices. A DLNA renderer is an optional, cheap extra for
  non-Spotify audio.

## Alexa constraints found in the spike

- en-GB self-service music skills are refused (`DENIED_FEATURE_ACCESS`). en-US works.
  Every Echo in a target group must be set to **English (United States)**. Steve now
  has an en-US locale too, so it keeps working.
- A music skill needs an AWS Lambda ARN endpoint. SMAPI accepts an HTTPS URL, but the console
  rejects it. Use a thin Lambda proxy (one per region: EU and NA) that forwards to the server, with
  a non-default User-Agent, because Cloudflare blocks `Python-urllib`.
- The build needs **full Alexa request-signature verification** on `/skill` (the
  spike only checks the header shape).
- The catalogue must be associated with the skill before it can be uploaded. Ingestion
  takes minutes to hours.
