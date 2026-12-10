# Issue for alexapy: https://gitlab.com/keatontaylor/alexapy/-/issues/new (GitLab, not GitHub). Ready to file, not filed

> Log lines captured 10 Dec 2026 with the workaround off (read-only calls, copy of the cookie store).
> Filing is Marc's call, from his GitLab account: paste everything below the line.

---

**Title:** amazon.co.uk: `/api/endpoints` returns `eu-api-alexa.amazon.co.uk`, then multi-room calls fail with "Unexpected Alexa website API endpoint"

**Version:** alexapy 1.40.1, Python 3.12.3, account on `amazon.co.uk`.

**What happens**

`AlexaAPI._get_alexa_api_base()` takes `websiteApiUrl` from `https://alexa.amazon.co.uk/api/endpoints`. For a UK
account Amazon returns `https://eu-api-alexa.amazon.co.uk`. That isn't one of the hosts alexapy accepts, so the
music-group call raises:

```
/api/endpoints GET https://alexa.amazon.co.uk/api/endpoints returned 200:OK:application/json
Using websiteApiUrl from /api/endpoints: https://eu-api-alexa.amazon.co.uk
get_multiroom_music_groups -> ValueError('Unexpected Alexa website API endpoint')
```

On the same login, `get_devices` and the phoenix room-group read work. `get_multiroom_music_groups` fails, and
so do `create_multiroom_music_group` and the room-group writes, which go through the same base.

**Workaround**

Pin the base before the first call:

```python
login._alexa_api_url = "https://eu-api-alexa.amazon.com"   # const.ALEXA_API_EU
```

After that, every call works: devices, music groups (create and delete), phoenix room-group reads and writes,
`run_custom`, stop and volume.

**Suggested fix**

Map the `websiteApiUrl` that Amazon returns onto the known API hosts. Either accept
`eu-api-alexa.amazon.co.uk` (and its `.de`/`.fr`/`.it`/`.es` equivalents, if Amazon returns those too) as an alias
of `ALEXA_API_EU`, or fall back to `ALEXA_API_EU` for EU marketplaces when the returned host isn't recognised,
instead of raising.
