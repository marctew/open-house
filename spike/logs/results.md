# Open House spike: results

Date: · Invocation alias that worked: · Catalogue type that uploaded: · Locale accepted:

| Test | Music skill | Radio skill | Notes |
|------|-------------|-------------|-------|
| A single Echo | | | |
| A group in sync | | | one fetch per group or per member? |
| A Everywhere | | | |
| B text command → single | | | median / max start time |
| B text command → group | | | median / max start time |
| C 60 min endless | | | GetNextItem calls? |
| D 10 min silence | | | |
| E volume / stop / pause | | | rate limit observed |
| F sequential groups | | | device/group ID in request? which field |
| G catalogue routing | | | |
| AAC vs MP3 accepted | | | mp3 / aac (ADTS) / m4a (fMP4) / HLS |
| Duration fields that worked | | | none / long |

## Surprises


## 2026-12-09 evening: custom-skill (AudioPlayer) route, en-GB

| Test | Result |
|---|---|
| Voice "Alexa, open house stream" on one Echo | ✅ plays |
| Code: alexapy text command to one Echo (Gaming Room) | ✅ about 1.3 s from command to stream connect and PlaybackStarted |
| Text command sent to a group device (TestGroup) | ❌ ignored, no skill request |
| "open house stream on test group" | ❌ "didn't find a group or device named house" |
| Text command to a **member** of TestGroup (Gaming Room + Upper Hallway) | ✅ **plays on both, in sync** (Marc, by ear). Launch arrives with the member's deviceId; AudioPlayer events come from a third deviceId (the group) |
| Second member launched while playing | the group player stops and restarts (one player per group) |

Open: why playback goes to the group (only seen since TestGroup existed; maybe a default/preferred
speaker setting?); behaviour when an Echo is in several groups (Everywhere); start-up offset; drift over time.
