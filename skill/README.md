# Alexa skill (custom, AudioPlayer)

A copy of the live skill, so it can be rebuilt if it's ever lost. It stays in the **development** stage,
private to the account. The skill id is in `.env` as `SKILL_ID`.

- `skill.json`: the manifest. The endpoint is `https://openhouse.marctew.com/skill`, using the
  Cloudflare wildcard certificate.
- `interaction_model.en-GB.json`: invocation "house stream", the built-in AudioPlayer intents and `PlayIntent`.

**Rebuild by hand:** Alexa developer console → Create skill → Custom → Provision your own. Paste the
JSON into the JSON editor and the manifest fields. Set the endpoint to HTTPS with the "wildcard certificate"
option, and enable the Audio Player interface. Build, then put the new skill id in `.env`.

**Or with the ASK CLI** (`ask smapi create-skill-for-vendor --manifest file:skill.json`, then
`ask smapi set-interaction-model --skill-id … --stage development --locale en-GB --interaction-model file:interaction_model.en-GB.json`).

Changing the invocation name means updating `TRIGGER_PHRASE` (or Settings → Trigger phrase) to match,
e.g. "open <new name>".
