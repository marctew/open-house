# Alexa Music, Radio and Podcast Skill API (MRPS): reference for an en-GB live-stream spike

Compiled 2026-12-09.

## 0. READ FIRST: where this came from and how much to trust it

**developer.amazon.com could not be reached from this session.** The network allowlist refused it, and web.archive.org and gist.githubusercontent.com were refused too. So I could **not** copy Amazon's example JSON blocks word for word. This is what I used instead, marked on every item below:

| Tag | Source | Trust |
|---|---|---|
| **[SMAPI-MODEL]** | Amazon's own npm package `ask-smapi-model@1.24.0` (`index.d.ts` / `spec.json`), the generated model of the Skill Management API. | Authoritative. Exact enum values and field names. |
| **[ASK-CLI]** | Amazon's `ask-cli@2.30.7`, installed locally. The `ask smapi <cmd> --help` output is pasted verbatim. | Authoritative. |
| **[LEXSTREAM]** | Go module `github.com/mlctrez/lexstream@v0.3.0`, fetched from proxy.golang.org. Its `amsapi/doc.go` says: *"The documentation text was copied as is from the Alexa documentation site with minor corrections and formatting."* Each struct links to the Amazon doc anchor it came from. JSON field names come from the Go struct tags. | High for field names and copied doc text. It is a third-party transcription (2023). Some of its `omitempty` choices are its own, not Amazon's. |
| **[GIST]** | `gist.github.com/ryanlowdermilk/5a370a27b7ed9f766e0232cb14423177`, a working sample music-skill Lambda. Read through a summariser as key paths and values, not verbatim. | Corroboration only. |
| **[SEARCH]** | Web-search snippets of the Amazon doc pages, at the URLs listed. Paraphrased, not verbatim. | Medium. Check against the live page. |

The JSON examples below are **put together from these field definitions. They are NOT Amazon's verbatim examples.** Before you rely on any of them, open the cited Amazon URL in a browser and diff. To get the verbatim blocks, allow `developer.amazon.com` in this session's network settings and re-run.

Amazon doc URLs (canonical):
- API overview: https://developer.amazon.com/en-US/docs/alexa/music-skills/api-reference-overview.html
- Components reference (Content, Item, Stream, PlaybackMethod, RequestContext…): https://developer.amazon.com/en-US/docs/alexa/music-skills/api-components-reference.html
- Alexa.Media.Search: https://developer.amazon.com/en-US/docs/alexa/device-apis/alexa-media-search.html
- Alexa.Media.Playback: https://developer.amazon.com/en-US/docs/alexa/device-apis/alexa-media-playback.html
- Alexa.Audio.PlayQueue: https://developer.amazon.com/en-US/docs/alexa/device-apis/alexa-audio-playqueue.html
- Alexa.Media.PlayQueue: https://developer.amazon.com/en-US/docs/alexa/device-apis/alexa-media-playqueue.html
- Error responses: https://developer.amazon.com/en-US/docs/alexa/music-skills/api-error-response.html
- Catalog reference: https://developer.amazon.com/en-US/docs/alexa/music-skills/catalog-reference.html
- Upload catalogs: https://developer.amazon.com/docs/music-skills/upload-catalogs.html
- Steps to build: https://developer.amazon.com/en-US/docs/alexa/music-skills/steps-to-create-a-music-skill.html
- Manifest examples: https://developer.amazon.com/en-US/docs/alexa/smapi/skill-manifest-examples.html
- Event subscriptions: https://developer.amazon.com/en-US/docs/alexa/music-skills/event-subscriptions.html
- Premium audio / Endpoint: https://developer.amazon.com/en-US/docs/alexa/music-skills/premium-audio-badging-drm.html
- Troubleshooting: https://developer.amazon.com/en-US/docs/alexa/music-skills/troubleshooting.html

### Envelope (applies to everything)
The Lambda receives a **top-level `{ "header": {...}, "payload": {...} }`** object and returns the same shape. There is no `directive` or `event` wrapper, unlike Smart Home. [LEXSTREAM `amsapi/common.go` `Request`/`Response`; GIST: "header and payload at the top level, with no event or directive wrapper"]

```go
// [LEXSTREAM] amsapi/header/header.go (verbatim)
type Header struct {
	Namespace      Namespace `json:"namespace"`
	Name           Name      `json:"name"`
	MessageId      string    `json:"messageId"`
	PayloadVersion string    `json:"payloadVersion"`
}
const AlexaAudioPlayQueue Namespace = "Alexa.Audio.PlayQueue"
const AlexaMediaPlayback Namespace = "Alexa.Media.Playback"
const AlexaMediaPlayQueue Namespace = "Alexa.Media.PlayQueue"
const AlexaMediaSearch Namespace = "Alexa.Media.Search"
const AlexaUserPreference Namespace = "Alexa.UserPreference"
// Response name = request name + ".Response", e.g. "Initiate.Response"
const V1 = "1.0"   // payloadVersion used for all MRPS responses
```

Response `header.messageId`: lexstream generates a fresh UUID. The gist reuses fixed IDs. The docs I could reach don't say whether it must echo the request's messageId. **Not confirmed.** A fresh UUID worked in both samples.

---

## 1. Alexa.Media.Search: GetPlayableContent

Source URL: https://developer.amazon.com/en-US/docs/alexa/device-apis/alexa-media-search.html#getplayablecontent-directive

### Request payload fields [LEXSTREAM `amsapi/search.go`, verbatim struct tags]
```go
type GetPlayableContent struct {
	RequestContext    RequestContext            `json:"requestContext"`
	Filters           Filter                    `json:"filters"`
	SelectionCriteria ResolvedSelectionCriteria `json:"selectionCriteria"`
}
type RequestContext struct { User User `json:"user"`; Location Location `json:"location,omitempty"` }
type User struct { Id string `json:"id"`; AccessToken string `json:"accessToken,omitempty"` }
type Location struct { OriginatingLocale string `json:"originatingLocale,omitempty"`; CountryCode string `json:"countryCode,omitempty"` }
type Filter struct { ExplicitLanguageAllowed bool `json:"explicitLanguageAllowed"` }
type ResolvedSelectionCriteria struct { Attributes []ResolvedSelectionCriteriaAttribute `json:"attributes"` }
type ResolvedSelectionCriteriaAttribute struct {
	Type     types.EntityType `json:"type"`      // TRACK, ALBUM, ARTIST, PLAYLIST, GENRE, STATION, MEDIA_TYPE, RELEASE_WINDOW, SORT_TYPE, FOLLOW_STATUS, TOPIC_NAME
	EntityId string           `json:"entityId,omitempty"`   // your catalog entity id when resolved
	Value    string           `json:"value,omitempty"`
}
```

Example request (assembled, not verbatim):
```json
{
  "header": {
    "messageId": "2cae4d53-6bc1-4f8f-aa98-7dd2727bb84e",
    "namespace": "Alexa.Media.Search",
    "name": "GetPlayableContent",
    "payloadVersion": "1.0"
  },
  "payload": {
    "requestContext": {
      "user": { "id": "amzn1.ask.account.XXXX", "accessToken": "<only if account linking>" },
      "location": { "originatingLocale": "en-GB", "countryCode": "GB" }
    },
    "filters": { "explicitLanguageAllowed": true },
    "selectionCriteria": {
      "attributes": [
        { "type": "PLAYLIST", "entityId": "playlist.lounge" }
      ]
    }
  }
}
```

Doc notes [SEARCH, alexa-media-search page]:
- The skill can receive this request "with an empty selectionCriteria attributes list. Your skill must respond with the user's most recently played media."
- "A response time longer than 0.5 seconds might cause your skill to fail certification."
- "The TRACK entity's content field is required" (music entity table).

### Success response [LEXSTREAM `amsapi/search.go`; GIST corroborates]
```go
type GetPlayableContentResponse struct { Content Content `json:"content"` }
type Content struct {
	Id       string         `json:"id"`
	Actions  ContentActions `json:"actions"`
	Metadata MediaMetadata  `json:"metadata"`
}
type ContentActions struct { Playable bool `json:"playable"`; Browsable bool `json:"browsable"` }
```
Example (assembled; key paths match GIST `payload.content.id`, `payload.content.metadata.type`, `name.speech.type=PLAIN_TEXT`, `art.sources[].size/widthPixels/heightPixels`):
```json
{
  "header": {
    "messageId": "5f0a0b1c-8a52-4c3b-9a50-0e2a3c9f1d11",
    "namespace": "Alexa.Media.Search",
    "name": "GetPlayableContent.Response",
    "payloadVersion": "1.0"
  },
  "payload": {
    "content": {
      "id": "station.lounge",
      "actions": { "playable": true, "browsable": false },
      "metadata": {
        "type": "STATION",
        "name": {
          "speech": { "type": "PLAIN_TEXT", "text": "lounge radio" },
          "display": "Lounge Radio"
        },
        "art": {
          "sources": [
            { "url": "https://example.com/art/600.png", "size": "X_LARGE", "widthPixels": 600, "heightPixels": 600 }
          ]
        }
      }
    }
  }
}
```
`metadata.type` values (copied doc text, [LEXSTREAM `amsapi/metadata.go`] from components-reference#mediametadata): `ALBUM` (Music only), `ARTIST` (Music only), `GENRE` (Music only), `PLAYLIST`, `PROGRAM` (Podcast only), `STATION` (Radio only), `TRACK` (Music only).

> Spike implication: in a *music* (ON_DEMAND) skill, `STATION` is documented as "Radio only". For a music skill, return `PLAYLIST` (or `TRACK`) as the content type that fronts your endless stream.

### Error response
Doc: "Your skill must respond with a media-specific CONTENT_NOT_FOUND message. This message is associated with an Alexa.Media.ErrorResponse event or an Alexa.ErrorResponse event." [SEARCH, alexa-media-search page]

[LEXSTREAM `amsapi/response/error.go`, linking https://developer.amazon.com/en-US/docs/alexa/music-skills/api-error-response.html]:
```json
{
  "header": {
    "messageId": "…uuid…",
    "namespace": "Alexa.Media",
    "name": "ErrorResponse",
    "payloadVersion": "1.0"
  },
  "payload": {
    "type": "CONTENT_NOT_FOUND",
    "message": "No content matched the request"
  }
}
```
General errors use `"namespace": "Alexa", "name": "ErrorResponse", "payloadVersion": "3.0"`. Audio errors use `"namespace": "Alexa.Audio", "name": "ErrorResponse", "payloadVersion": "1.0"` with `retryPeriod`. The payload is `{type, subtypes?, message, retryPeriod?}`.

Error `type` values [LEXSTREAM `amsapi/types/error.go`]:
- General (`Alexa`): `ACCOUNT_PROBLEM` (subtypes `INACTIVE_SUBSCRIPTION`, `NOT_SUBSCRIBED`, `PAYMENT_PROBLEM`), `EXPIRED_AUTHORIZATION_CREDENTIAL`, `INTERNAL_ERROR`, `INVALID_AUTHORIZATION_CREDENTIAL`, `INVALID_DIRECTIVE`, `RATE_LIMIT_EXCEEDED`
- Media (`Alexa.Media`): `CONTENT_FILTERED` (subtype `EXPLICIT_LANGUAGE_FILTER`), `INSUFFICIENT_USER_SUBSCRIPTION`, `INVALID_ITEM`, `ITEM_NOT_FOUND`, `CRITERIA_NOT_FOUND` (subtype `NO_FOLLOWED_CONTENT`), `CONTENT_NOT_FOUND`, `GEOGRAPHICAL_RESTRICTION_ERROR`, `DEVICE_LIMIT_REACHED`
- Audio (`Alexa.Audio`): `SKIP_LIMIT_REACHED`, with `retryPeriod` `HOURLY` | `DAILY` | `UNKNOWN`

---

## 2. Alexa.Media.Playback: Initiate

Source URL: https://developer.amazon.com/en-US/docs/alexa/device-apis/alexa-media-playback.html#initiate-directive, plus components-reference (#playbackmethod, #item, #stream, …)

### Request payload [LEXSTREAM `amsapi/playback.go`]
```go
type Initiate struct {
	RequestContext       RequestContext `json:"requestContext"`
	Filters              Filter         `json:"filters"`
	ContentId            string         `json:"contentId"`            // = content.id you returned from GetPlayableContent
	CurrentItemReference MediaReference `json:"currentItemReference"`
	PlaybackModes        PlaybackModes  `json:"playbackModes"`        // {shuffle: bool, loop: bool}
}
type MediaReference struct { Namespace string `json:"namespace"`; Name string `json:"name"`; Value ItemReference `json:"value"` }
type ItemReference struct { Id string `json:"id"`; QueueId string `json:"queueId"`; ContentId string `json:"contentId"` }
```

### Response: copied doc text and field tags [LEXSTREAM]
```go
type InitiateResponse struct { PlaybackMethod PlaybackMethod `json:"playbackMethod"` }
type PlaybackMethod struct {
	// The type of the playback method. The only allowed value is ALEXA_AUDIO_PLAYER_QUEUE.
	Type string `json:"type"`
	// The identifier for this play queue that is opaque to Alexa. ...
	Id string `json:"id"`
	Controls []QueueControl `json:"controls,omitempty"`
	Rules QueueRules `json:"rules,omitempty"`
	FirstItem Item `json:"firstItem"`
}
// QueueControl: type ADJUST|COMMAND|TOGGLE; name SEEK_POSITION|NEXT|PREVIOUS|SHUFFLE|LOOP; enabled bool; selected bool
// "if the enablement status of a control isn't specified, Alexa assumes the control is disabled."
type QueueRules struct { Feedback QueueFeedbackRule `json:"feedback"` }   // {type:"PREFERENCE", enabled:bool}
type Item struct {
	Id string `json:"id"`
	PlaybackInfo PlaybackInfo `json:"playbackInfo"`        // {type: DEFAULT|SAMPLE|AD}
	// For playbackInfo types DEFAULT and SAMPLE, the value is an instance of MediaMetadata, where the metadata
	// type field can be TRACK (for music), STATION (for radio), or PROGRAM (for podcasts).
	Metadata MediaMetadata `json:"metadata"`
	// Duration of the item in milliseconds. If the item is a live stream, do not return this field.
	DurationInMilliseconds int `json:"durationInMilliseconds,omitempty"`
	Controls []ItemControl `json:"controls,omitempty"`     // ADJUST/SEEK_POSITION, COMMAND/NEXT, COMMAND/PREVIOUS
	Rules ItemRules `json:"rules"`                         // {feedbackEnabled: bool}
	Stream Stream `json:"stream"`
	Feedback *Feedback `json:"feedback,omitempty"`        // {type:"PREFERENCE", value:"POSITIVE"|...}
}
type Stream struct {
	Id string `json:"id"`
	// URI of the stream (file or audio-chunk playlist). ... URIs must be HTTPS.
	Uri string `json:"uri"`
	OffsetInMilliseconds int `json:"offsetInMilliseconds,omitempty"`     // Defaults to 0.
	EndOffsetInMilliseconds int `json:"endOffsetInMilliseconds,omitempty"`
	// ISO 8601 ... e.g. 2019-01-29T07:00:00.000Z
	ValidUntil time.Time `json:"validUntil,omitempty"`
}
```
Art sources (components-reference#artsource, copied text): `url` (HTTPS, PNG/JPG), `size` `X_SMALL`(~48) | `SMALL`(60) | `MEDIUM`(110) | `LARGE`(256) | `X_LARGE`(600), `widthPixels`, `heightPixels`.

`validUntil` [SEARCH, components reference]: ISO 8601. Ideally at least 15 minutes ahead. If omitted, it defaults to about 60 seconds after the skill returns the stream. It "marks the last moment a stream can be started. Once playback begins, it may run to completion." Media.PlayQueue doc [SEARCH]: "if your skill's Stream URIs don't expire, or if the URI expiration period (stream.validUntil field) is always longer than 24 hours, your skill need not support the GetItem API." **For an endless stream, set `validUntil` far ahead (more than 24 h) and you can skip GetItem.**

`contentProtection`: I did not find this field. DRM and premium audio exist (MSK.2021.1, the premium-audio-badging-drm page), but I could not get its field names. **Not confirmed. Omit it.**

### LIVE stream: the answer
- **Omit `durationInMilliseconds`.** Copied doc text: *"Duration of the item in milliseconds. If the item is a live stream, do not return this field."* [LEXSTREAM, from components-reference#item; SEARCH confirms the same sentence.]
- **Radio skill:** `firstItem.metadata.type = "STATION"` ("STATION (for radio)").
- **Music skill:** `metadata.type = "TRACK"` (items in music skills are TRACK).
- There is **no `isLive` flag and no `LIVE_STATION` type** in anything I could find. The only signal is that the duration is absent, plus the STATION type for radio. (The Content description says a content object "can represent a single track, an album, a playlist, a custom station, a live station, or a program". That is prose, not an enum.)
- Disable `SEEK_POSITION`/`NEXT`/`PREVIOUS` controls, so Alexa says skipping isn't allowed and doesn't send GetNextItem on "next" [SEARCH, audio-playqueue page: "When the currently playing track has the NEXT control disabled … the GetNextItem request isn't sent to the skill."]

Example Initiate.Response for a live item in a **music** skill (assembled; the key paths match GIST exactly):
```json
{
  "header": {
    "messageId": "c5d3f1a2-0b8e-4c55-9a3e-6f1d2e3c4b5a",
    "namespace": "Alexa.Media.Playback",
    "name": "Initiate.Response",
    "payloadVersion": "1.0"
  },
  "payload": {
    "playbackMethod": {
      "type": "ALEXA_AUDIO_PLAYER_QUEUE",
      "id": "queue-<uuid>",
      "rules": { "feedback": { "type": "PREFERENCE", "enabled": false } },
      "controls": [
        { "type": "COMMAND", "name": "NEXT", "enabled": false },
        { "type": "COMMAND", "name": "PREVIOUS", "enabled": false }
      ],
      "firstItem": {
        "id": "live-1",
        "playbackInfo": { "type": "DEFAULT" },
        "metadata": {
          "type": "TRACK",
          "name": { "speech": { "type": "PLAIN_TEXT", "text": "lounge live" }, "display": "Lounge Live" },
          "art": { "sources": [ { "url": "https://example.com/art/600.png", "size": "X_LARGE", "widthPixels": 600, "heightPixels": 600 } ] }
        },
        "controls": [
          { "type": "ADJUST", "name": "SEEK_POSITION", "enabled": false },
          { "type": "COMMAND", "name": "NEXT", "enabled": false },
          { "type": "COMMAND", "name": "PREVIOUS", "enabled": false }
        ],
        "rules": { "feedbackEnabled": false },
        "stream": {
          "id": "live-1",
          "uri": "https://stream.example.com/live.aac",
          "offsetInMilliseconds": 0,
          "validUntil": "2099-12-31T23:59:59.000Z"
        }
      }
    }
  }
}
```
(For radio: the same, with `"type": "STATION"` in `firstItem.metadata`.) MediaMetadata can also carry `authors[]`, `artists[]` and `album` objects with `{name:{speech,display}}` [LEXSTREAM]. Check the exact key names on the components page.

---

## 3. Alexa.Audio.PlayQueue: GetNextItem / GetPreviousItem (and JumpToItem)

Note the namespace: these are **`Alexa.Audio.PlayQueue`**, not `Alexa.Media.PlayQueue`. Source: https://developer.amazon.com/en-US/docs/alexa/device-apis/alexa-audio-playqueue.html

[LEXSTREAM `amsapi/playqueue.go`, copied doc text]:
```go
// GetNextItem is sent to the skill when a content queue exists and playback has started on the Alexa device.
type GetNextItem struct {
	RequestContext *RequestContext `json:"requestContext"`
	CurrentItemReference *ItemReference `json:"currentItemReference"`   // {id, queueId, contentId}
	// true if the user explicitly asked to skip ... false if the current track ... will soon end and the next item is needed.
	IsUserInitiated bool `json:"isUserInitiated,omitempty"`
}
type GetNextItemResponse struct {
	// When this value is false, the item field must be present and contain a non-null value.
	// When this value is true, the item field must be absent or set to null.
	IsQueueFinished bool `json:"isQueueFinished"`
	Item *Item `json:"item"`
}
type GetPreviousItem struct { RequestContext; CurrentItemReference }   // same fields
type GetPreviousItemResponse struct { Item *Item `json:"item"` }
type JumpToItem struct { RequestContext; CurrentItemReference; TargetItemId string `json:"targetItemId"` }
type JumpToItemResponse struct { Item *Item `json:"item"` }
```
Example GetNextItem.Response, end of queue (assembled):
```json
{
  "header": { "messageId": "…uuid…", "namespace": "Alexa.Audio.PlayQueue", "name": "GetNextItem.Response", "payloadVersion": "1.0" },
  "payload": { "isQueueFinished": true }
}
```
Example with a next item (GIST key paths: `payload.isQueueFinished:false`, `payload.item.{id,playbackInfo,metadata,controls,rules,stream}`):
```json
{
  "header": { "messageId": "…uuid…", "namespace": "Alexa.Audio.PlayQueue", "name": "GetNextItem.Response", "payloadVersion": "1.0" },
  "payload": { "isQueueFinished": false, "item": { "…": "same Item shape as firstItem in §2" } }
}
```
GetPreviousItem with nothing before: the docs I could reach don't state the exact reply. The likely reply is a media error (`ITEM_NOT_FOUND`), but that is **not confirmed**. With PREVIOUS disabled it shouldn't be sent at all.

[SEARCH, audio-playqueue page]: "GetNextItem and GetPreviousItem aren't required for radio content" (optional for radio). For a music skill they're required (the manifest below lists them).

**Live-stream behaviour:** GetNextItem is sent to buffer the next item as the current one nears its end. With no duration and a never-ending stream, that "near end" moment shouldn't arrive. If the stream drops, the device may then ask for the next item. The docs I could reach don't describe reconnect behaviour. For a spike, answer GetNextItem by returning the same live item again with a new `item.id`. That re-tunes the stream on dropout. `isQueueFinished: true` would end playback.

---

## 4. Every request a music or radio skill can receive

From the manifest model and samples (namespaces and names) [LEXSTREAM `infra/skill/create.go` comment "first four are always required"; LEXSTREAM README; SEARCH overview page]:

| Namespace | Request name | Required? | Response name |
|---|---|---|---|
| `Alexa.Media.Search` | `GetPlayableContent` | Required (music and radio) | `GetPlayableContent.Response` |
| `Alexa.Media.Playback` | `Initiate` | Required | `Initiate.Response` |
| `Alexa.Media.Playback` | `Reinitiate` | Optional (unclear when it's sent; lexstream left it as a TODO) | `Reinitiate.Response` (same payload as Initiate, per lexstream) |
| `Alexa.Audio.PlayQueue` | `GetNextItem` | Required for music, optional for radio | `GetNextItem.Response` |
| `Alexa.Audio.PlayQueue` | `GetPreviousItem` | Required for music (declared together), optional for radio | `GetPreviousItem.Response` |
| `Alexa.Audio.PlayQueue` | `JumpToItem` | Optional (Alexa app queue view) | `JumpToItem.Response` |
| `Alexa.Media.PlayQueue` | `GetItem` | Optional. Resume after the stream URI expires; not needed if `validUntil` is more than 24 h ahead | `GetItem.Response` |
| `Alexa.Media.PlayQueue` | `GetView` | Optional (show current and next items) | — |
| `Alexa.Media.PlayQueue` | `SetShuffle`, `SetLoop`, `SetRepeat` | Optional | — |
| `Alexa.UserPreference` | (feedback / thumbs; names not retrieved) | Optional | — |

Minimal viable set for the spike: **GetPlayableContent, Initiate, GetNextItem, GetPreviousItem** (the minimum music-skill manifest). For an undeclared or unknown request, return a general `Alexa`/`ErrorResponse` `INVALID_DIRECTIVE` (§1).

**There are no Play, Pause or Resume requests to the skill.** Transport (pause, resume, stop, volume) is handled by Alexa and the device. I found no `Alexa.Media.Playback` Play/Pause directive sent to MRPS skills, and no `NotifyEvents`. "AudioPlayer"-style PlaybackStarted/Stopped/Finished requests do **not** go to the skill endpoint. Playback reporting is a separate, optional **Event Subscriptions** feature [SEARCH, event-subscriptions page]: manifest `events.endpoint.uri` plus `events.subscriptions[].eventName` (e.g. `AUDIO_ITEM_PLAYBACK_STARTED`). Event types: `ItemPlaybackStarted`, `ItemPlaybackStopped`, `ItemPlaybackFailed` and a fourth I couldn't retrieve. Payload format: **not retrieved.**

---

## 5. Request context: who is asking

[LEXSTREAM, linking components-reference#requestcontext / #user / #location]:
```json
"requestContext": {
  "user":     { "id": "<string>", "accessToken": "<string, only with account linking>" },
  "location": { "originatingLocale": "en-GB", "countryCode": "GB" }
}
```
- `user.id`: the per-skill Alexa user id.
- `user.accessToken`: present when account linking is set up.
- `location`: copied text: "Use this information to enforce geographical restrictions on content or decide which language version of metadata to return."
- **Endpoint object:** copied text: "If the music service provider supports premium audio in their skill, requests for GetItem, GetNextItem, GetPreviousItem, and JumpToItem contain an Endpoint object in the RequestContext containing information about what types of audio quality streams are supported on the target device." [LEXSTREAM; SEARCH confirms that it "isn't used by the other Music Skill APIs".] Its field names were not retrieved. It only appears for premium-audio skills.
- **Device ID / multi-room group:** I found **nothing** that identifies the target device or a multi-room group in GetPlayableContent or Initiate. As far as the reachable sources show, the skill can't tell which device or group asked. **Treat this as not available.**

---

## 6. Audio formats and HTTPS

- MRPS-specific copied text: Stream `uri` = "URI of the stream (file or audio-chunk playlist) … sent to the Alexa device media player … URIs must be HTTPS." Art URLs must be HTTPS. [LEXSTREAM from components-reference#stream]
- I couldn't retrieve an MRPS-specific format list. The general Alexa AudioPlayer requirements (custom-skill AudioPlayer reference, [SEARCH]): **AAC/MP4, MP3, PLS, M3U/M3U8, HLS**, at 16–384 kbps. HTTPS on **port 443**, with a valid certificate from a trusted authority (**no self-signed**). Every stream inside a playlist must meet the same rules.
- Community report [SEARCH, music-assistant discussion]: the hostname must resolve to a **public IP**. Private-IP hosts are refused.
- For a self-hosted live stream, the safest choices are MP3 or AAC (ADTS) over Icecast-style HTTP 200 chunked, or HLS. Raw ADTS isn't named explicitly. "AAC/MP4" is the documented wording.

---

## 7. Skill manifest (skill.json)

### Schema [SMAPI-MODEL `v1.skill.Manifest.MusicApis`, verbatim]
```ts
interface MusicApis {
  'regions'?: { [key: string]: LambdaRegion };      // { endpoint: { uri } }
  'endpoint'?: LambdaEndpoint;                      // { uri: <Lambda ARN>, sslCertificateType?: 'SelfSigned'|'Wildcard'|'Trusted' }
  'capabilities'?: Array<MusicCapability>;          // { namespace, name, version }
  'interfaces'?: Array<MusicInterfaces>;            // { namespace (required), version?, requests?: [{ name }] }
  'locales'?: { [key: string]: LocalizedMusicInfo };// { promptName?, aliases?: [{name}] (minItems 1), features?: [{name}], wordmarkLogos?: [{uri}] }
  'contentTypes'?: Array<MusicContentType>;         // { name: 'ON_DEMAND' | 'RADIO' | 'PODCAST' }
}
// SkillManifestApis has 'music'?: MusicApis
```
Permissions enum includes `alexa::music:cast` (not needed here).

### Example: music (ON_DEMAND) skill, en-GB (assembled from the schema plus the LEXSTREAM create.go interfaces)
```json
{
  "manifest": {
    "manifestVersion": "1.0",
    "publishingInformation": {
      "locales": {
        "en-GB": { "name": "Lounge Live", "summary": "Spike", "description": "Spike" }
      },
      "isAvailableWorldwide": false,
      "distributionCountries": ["GB"],
      "category": "STREAMING_SERVICE"
    },
    "apis": {
      "music": {
        "endpoint": { "uri": "arn:aws:lambda:eu-west-1:123456789012:function:mrps-proxy" },
        "interfaces": [
          { "namespace": "Alexa.Media.Search",    "version": "1.0", "requests": [ { "name": "GetPlayableContent" } ] },
          { "namespace": "Alexa.Media.Playback",  "version": "1.0", "requests": [ { "name": "Initiate" } ] },
          { "namespace": "Alexa.Audio.PlayQueue", "version": "1.0", "requests": [ { "name": "GetNextItem" }, { "name": "GetPreviousItem" } ] }
        ],
        "locales": {
          "en-GB": {
            "promptName": "Lounge Live",
            "aliases": [ { "name": "lounge live" } ],
            "features": [ { "name": "EXPLICIT_LANGUAGE_FILTER" } ]
          }
        },
        "contentTypes": [ { "name": "ON_DEMAND" } ]
      }
    }
  }
}
```
Caveats: `category` value and the publishingInformation details aren't verified against the MRPS manifest example. Lexstream used only `locales.name`, `isAvailableWorldwide`, `distributionMode`. Optional `Alexa.Media.PlayQueue` block [LEXSTREAM]: `requests` `GetItem`, `GetView`, `SetShuffle`, `SetRepeat`, `SetLoop`. Use `regions` (`{"EU": {"endpoint": {"uri": "…"}}}`-style keys) if you want an EU Lambda as a regional endpoint. Key names follow the standard manifest region codes (`NA`, `EU`, `FE`). That's a standard-manifest assumption, not MRPS-verified.

### Radio skill
Same `apis.music` block with `"contentTypes": [ { "name": "RADIO" } ]`, metadata type `STATION`, and the catalog `AMAZON.BroadcastChannel`. GetNextItem/GetPreviousItem are optional for radio. **Radio skills are gated** (see §10).

Invocation name rules: music skills don't use a custom-skill invocation name. They use `locales.<loc>.promptName` plus **`aliases`** ("up to three aliases" [SEARCH, steps page]). Users who already have the skill must disable and re-enable it for alias changes to apply.

---

## 8. Catalogs

### Allowed types and usages [SMAPI-MODEL, verbatim enums]
```
CatalogType  = 'AMAZON.BroadcastChannel' | 'AMAZON.Genre' | 'AMAZON.MusicAlbum' | 'AMAZON.MusicGroup' |
               'AMAZON.MusicPlaylist' | 'AMAZON.MusicRecording' | 'AMAZON.TerrestrialRadioChannel' | 'AMAZON.AudioRecording'
CatalogUsage = 'AlexaMusic.Catalog.BroadcastChannel' | 'AlexaMusic.Catalog.Genre' | 'AlexaMusic.Catalog.MusicAlbum' |
               'AlexaMusic.Catalog.MusicGroup' | 'AlexaMusic.Catalog.MusicPlaylist' | 'AlexaMusic.Catalog.MusicRecording' |
               'AlexaMusic.Catalog.TerrestrialRadioChannel' | 'AlexaTest.Catalog.AudioRecording'
```
Note: the usage is **`AlexaMusic.Catalog.BroadcastChannel`**, not "AlexaMedia…".

Pairings [SEARCH, upload-catalogs page]: "Playlists (collections of songs) | AMAZON.MusicPlaylist | AlexaMusic.Catalog.MusicPlaylist". Music skills: MusicRecording / MusicAlbum / MusicGroup / MusicPlaylist / Genre. Radio: BroadcastChannel (station catalog) / TerrestrialRadioChannel. Which ones are *mandatory* per skill type: **not retrieved.** A music skill needs at least one catalog to be associated before voice requests resolve.

### Playlist catalog [LEXSTREAM `catalog/common.go` + `playlist.go`, linking catalog-reference.html#playlist; used in a working upload]
```json
{
  "type": "AMAZON.MusicPlaylist",
  "version": 2.0,
  "locales": [ { "country": "GB", "language": "en" } ],
  "entities": [
    {
      "id": "playlist.lounge",
      "names": [ { "language": "en", "value": "Lounge Live" } ],
      "popularity": { "default": 100 },
      "lastUpdatedTime": "2026-12-09T00:00:00.000Z",
      "locales": [ { "country": "GB", "language": "en" } ],
      "alternateNames": [ { "language": "en", "values": [ "lounge", "the lounge stream" ] } ]
    }
  ]
}
```
- `popularity` = `{ "default": n, "overrides": [ { "locale": {country, language}, "value": n } ] }`
- Deletion: `{"id": "...", "lastUpdatedTime": "...", "deleted": true}`. Lexstream's code comment says `deleted: false` is rejected by the upload API, so omit the field instead.
- Track entities also take `languageOfContent[]`, `artists[{id,names,alternateNames}]`, `albums[{id,names,alternateNames,releaseType}]`. `releaseType` is on album references.
- `version` 2.0 is what lexstream used. Check the current version on the catalog-reference page.
- Time format used: `2006-01-02T15:04:05.999Z` (ISO 8601 UTC with milliseconds).

### BroadcastChannel (station) catalog
I couldn't retrieve a verbatim example. [SEARCH, catalog-reference page] says entities have required `id`, `names`, `popularity`, `lastUpdatedTime`, and optional `alternateNames`, `locales`, `deleted`, plus station fields reported as `channelId`, `callSign`, `frequency`. Those last three are **unverified search-summary names.** Shape by analogy:
```json
{
  "type": "AMAZON.BroadcastChannel",
  "version": 2.0,
  "locales": [ { "country": "GB", "language": "en" } ],
  "entities": [
    {
      "id": "station.lounge",
      "names": [ { "language": "en", "value": "Lounge Radio" } ],
      "popularity": { "default": 100 },
      "lastUpdatedTime": "2026-12-09T00:00:00.000Z"
    }
  ]
}
```

---

## 9. SMAPI / ASK CLI v2 commands [ASK-CLI 2.30.7 `--help`, verbatim flags]

```
ask smapi create-catalog --title <title> --type <type> --usage <usage> [-p profile]
    --type  ENUM: AMAZON.BroadcastChannel,AMAZON.Genre,AMAZON.MusicAlbum,AMAZON.MusicGroup,AMAZON.MusicPlaylist,AMAZON.MusicRecording,AMAZON.TerrestrialRadioChannel,AMAZON.AudioRecording
    --usage ENUM: AlexaMusic.Catalog.BroadcastChannel,AlexaMusic.Catalog.Genre,AlexaMusic.Catalog.MusicAlbum,AlexaMusic.Catalog.MusicGroup,AlexaMusic.Catalog.MusicPlaylist,AlexaMusic.Catalog.MusicRecording,AlexaMusic.Catalog.TerrestrialRadioChannel,AlexaTest.Catalog.AudioRecording
    (vendorId is filled in automatically from the ASK profile; the API body is {title,type,usage,vendorId})
    -> returns {id, title, type, usage, lastUpdatedDate, createdDate, associatedSkillIds}

# Easiest upload (CLI convenience command: create upload + multipart PUT to presigned URLs + complete):
ask smapi upload-catalog -c, --catalog-id <catalog-id> -f, --file <file> [-p profile]

# Manual v0 flow:
ask smapi create-content-upload -c,--catalog-id <id> [--number-of-upload-parts <n>]
    -> {id (uploadId), catalogId, status, presignedUploadParts:[{url, partNumber}], ...}
#   PUT the file bytes to each presigned url, record each response ETag
ask smapi complete-catalog-upload -c,--catalog-id <id> --upload-id <upload-id> --part-e-tags '[{"eTag":"...","partNumber":1}]'
ask smapi get-content-upload-by-id -c,--catalog-id <id> --upload-id <upload-id>
    -> status PENDING|PROCESSING|FAILED|SUCCEEDED; ingestionSteps[{name: UPLOAD|SCHEMA_VALIDATION, status, logUrl, errors}]

# Associate:
ask smapi associate-catalog-with-skill -s,--skill-id <skill-id> -c,--catalog-id <catalog-id>

# Other:
ask smapi list-catalogs-for-skill -s <skill-id>
ask smapi list-catalogs-for-vendor
ask smapi get-catalog -c <catalog-id>
ask smapi list-uploads-for-catalog -c <catalog-id>
# v1 alternative flow:
ask smapi generate-catalog-upload-url -c <id> --number-of-upload-parts <n>   -> {urlId, presignedUploadParts:[{url,partNumber,expiresAt}]}
ask smapi create-catalog-upload -c <id> --catalog-upload-request-body '<json>'  (Location {location} | PreSignedUrl)
```
REST paths [SMAPI-MODEL spec.json]: `POST /v0/catalogs`, `POST /v0/catalogs/{catalogId}/uploads`, `POST /v0/catalogs/{catalogId}/uploads/{uploadId}` (complete), `GET /v0/catalogs/{catalogId}/uploads/{uploadId}`, `PUT /v0/skills/{skillId}/catalogs/{catalogId}` (associate), `GET /v0/skills/{skillId}/catalogs`.

There is no `create-content-upload-url` command (that name doesn't exist). The v1 equivalent is `generate-catalog-upload-url`.

Skill creation: `ask smapi create-skill-for-vendor --manifest "file:skill.json"`. The steps page says radio providers "must use the ASK CLI to build" the skill [SEARCH].

---

## 10. Who can build it; en-GB; multi-room (likely BLOCKERS)

[SEARCH, understand-the-music-skill-api, troubleshooting and steps pages; the indexed copies are about 2–3 years old]:
- "Anyone can build a music skill for public distribution **in the United States**."
- Troubleshooting page: "music skills support only **US English**."
- **Radio skills:** "can only be created by **selected partners**" / "currently in developer preview". **Podcast** skills need an invitation from your Alexa Music, Radio, or Podcast representative.
- Conflicting: the API-reference overview lists supported locales including **en-GB** (de-DE, en-AU, en-CA, en-GB, en-IN, en-US, es-ES, es-MX, es-US, fr-CA, fr-FR, hi-IN, it-IT, ja-JP, pt-BR). This may apply to partner/podcast skills only.
- **Net:** a self-built *music* skill in **en-GB** may be rejected at create time, or may only work in en-US. A *radio* skill is very likely unavailable to you. Whether a development-stage (never certified) en-GB music skill works on your own UK-registered Echo is **not documented in what I could reach. Test this first** (create the skill with an en-GB locale and see whether SMAPI accepts it).
- No Echo registration requirement found. You test on devices signed in with the developer account.
- **Multi-room music (MRM):** Amazon's consumer help (amazon.com "Play Music with Multiple Alexa Devices", the Multi-Room Music skill page) says MRM works with Amazon Music, Spotify, Pandora, SiriusXM, iHeartRadio, TuneIn, Audible and "Alexa skills like NPR". **No developer doc found** that says whether third-party MRPS skills support MRM groups, or what's needed. Not documented. Must be tested.

## 11. Utterances

- Doc example [SEARCH, steps page]: **"Alexa, play top hits from awesome music"**, i.e. *play <content> from <alias>*. "on <alias>" is the common consumer form, but the docs example uses "from".
- Generic resume ("Alexa, play <alias>") sends GetPlayableContent with **empty selectionCriteria** → return the most recently played item (§1).
- Group targeting ("…on Everywhere" / "…in the Kitchen group") is parsed by Alexa and isn't visible to the skill (§5). Its behaviour for third-party music skills is **undocumented** (§10).
- The MusicGroup *custom-skill* intents aren't available for English (UK) [SEARCH]. This doesn't affect MRPS directly.
