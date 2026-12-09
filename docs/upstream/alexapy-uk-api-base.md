# Draft issue for alexapy (GitLab: keatontaylor/alexapy). Not filed yet

> Before filing: confirm which base URL alexapy picks without the workaround. Run once with
> `ALEXA_API_BASE=` (empty) and alexapy's debug logging on, then look for
> `Using websiteApiUrl from /api/endpoints: …` or `Falling back to default alexa API base: …`.
> Paste that line, and the status of the failing call, into the issue below. Sending it is Marc's call,
> from his GitLab account.

---

**Title:** amazon.co.uk: group/multi-room calls fail unless `_alexa_api_url` is pinned to `eu-api-alexa.amazon.com`

**Version:** alexapy 1.40.1, Python 3.12, account on `amazon.co.uk`.

**What happens**

`AlexaAPI._get_alexa_api_base()` resolves the REST base from `https://alexa.amazon.co.uk/api/endpoints`
(`websiteApiUrl`), falling back to `ALEXA_API_BASE[suffix]` or `https://alexa.amazon.co.uk`. With the
value it picks for this account, the multi-room and room-group calls (`get_multiroom_music_groups`,
`create_multiroom_music_group`, `get_appliance_groups` / `_update_appliance_group`) fail. Device and
text-command calls work.

Pinning the base before the first call fixes it:

```python
login._alexa_api_url = "https://eu-api-alexa.amazon.com"   # const.ALEXA_API_EU
```

After that, every call works: devices, music groups (create, delete), phoenix room-group reads and writes,
`run_custom`, stop and volume.

**Expected**

For `amazon.co.uk` (and probably `.de`, `.fr`, `.it`, `.es`), the base should be `ALEXA_API_EU`. Either the
`/api/endpoints` answer is wrong for these marketplaces, or the suffix lookup in `ALEXA_API_BASE` misses
`.co.uk` (the `removeprefix("amazon")` leaves `.co.uk`).

**Log line**

```
<paste the "Using websiteApiUrl…" / "Falling back…" line here>
<paste the failing call and its status here>
```

**Workaround** as above, which Open House applies through its `ALEXA_API_BASE` setting.
