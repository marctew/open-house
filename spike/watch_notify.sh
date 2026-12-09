#!/usr/bin/env bash
# Push to ntfy when (1) the catalogue upload leaves IN_PROGRESS, (2) Alexa first calls /skill,
# (3) an Echo first fetches a /stream. Exits once all three have fired or after 6 h.
# Needs NTFY_URL / NTFY_TOKEN in .env (ntfy user "openhouse", write-only to topic "openhouse").
cd "$(dirname "$0")"
set -a; . ./.env; set +a
C=amzn1.ask-catalog.cat.301ba23c-c8ac-49af-b250-e66bc6c6d24e
U=amzn1.ask-catalog.upl.9b821151-e419-45f1-9096-1d703eeeb8a7

push() {  # title, priority, tags, message
  curl -s -m 5 -H "Authorization: Bearer $NTFY_TOKEN" -H "Title: $1" -H "Priority: $2" \
       -H "Tags: $3" -d "$4" "$NTFY_URL" -o /dev/null
}

cat_done=0; skill_done=0; stream_done=0
skill_base=$(wc -l < logs/skill_requests.jsonl 2>/dev/null || echo 0)
stream_base=$(grep -c '"event": "connect"' logs/connections.jsonl 2>/dev/null || echo 0)
end=$(( $(date +%s) + 6*3600 ))

while (( $(date +%s) < end )) && (( cat_done + skill_done + stream_done < 3 )); do
  if (( !cat_done )); then
    r=$(ask smapi get-content-upload-by-id -c "$C" --upload-id "$U" 2>/dev/null)
    s=$(jq -r .status <<<"$r" 2>/dev/null)
    if [[ -n "$s" && "$s" != "IN_PROGRESS" && "$s" != "null" ]]; then
      steps=$(jq -r '[.ingestionSteps[] | .name+": "+.status] | join(", ")' <<<"$r")
      if [[ "$s" == "SUCCEEDED" ]]; then
        push "Open House: catalogue ready" high "white_check_mark,speaker" \
             "Amazon finished. Try 'Alexa, play open house' on the Gaming Room Echo. ($steps)"
      else
        push "Open House: catalogue $s" high "x,speaker" "Ingestion ended $s. $steps"
      fi
      jq '{status, ingestionSteps}' <<<"$r" > logs/catalog_upload.json
      cat_done=1
    fi
  fi
  if (( !skill_done )); then
    n=$(wc -l < logs/skill_requests.jsonl 2>/dev/null || echo 0)
    if (( n > skill_base )); then
      last=$(tail -n1 logs/skill_requests.jsonl | jq -r '"\(.event) \(.namespace // "").\(.name // "") auth=\(.auth // "-")"')
      push "Open House: Alexa called the skill!" high "tada,speaker" "First request: $last"
      skill_done=1
    fi
  fi
  if (( !stream_done )); then
    n=$(grep -c '"event": "connect"' logs/connections.jsonl 2>/dev/null || echo 0)
    if (( n > stream_base )) && tail -n 20 logs/connections.jsonl | grep '"event": "connect"' | grep -vq 'curl/'; then
      ua=$(grep '"event": "connect"' logs/connections.jsonl | grep -v 'curl/' | tail -n1 | jq -r '.ua // "?"')
      push "Open House: an Echo is streaming" high "loud_sound" "Stream fetch from UA: $ua"
      stream_done=1
    fi
  fi
  sleep 20
done
