#!/usr/bin/env bash
# Deploy the Open House proxy Lambda to eu-west-1 and us-east-1 (idempotent).
set -euo pipefail
cd "$(dirname "$0")"
SKILL_ID=amzn1.ask.skill.fcafdd4a-3a47-47ee-8cd3-832b26e2ea27
FN=openhouse-spike-proxy
ROLE=openhouse-spike-lambda
SECRET=$(grep '^OPENHOUSE_SECRET=' ../.env | cut -d= -f2-)
ACCT=$(aws sts get-caller-identity --query Account --output text)

if ! aws iam get-role --role-name $ROLE >/dev/null 2>&1; then
  aws iam create-role --role-name $ROLE --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name $ROLE \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  echo "role created; waiting for IAM propagation"; sleep 12
fi
ROLE_ARN=arn:aws:iam::$ACCT:role/$ROLE

rm -f proxy.zip && zip -qj proxy.zip handler.py
ENVJSON=$(jq -nc --arg u https://openhouse.marctew.com/skill --arg s "$SECRET" --arg k $SKILL_ID \
  '{Variables:{UPSTREAM_URL:$u,SECRET:$s,SKILL_ID:$k}}')

for R in eu-west-1 us-east-1; do
  if aws lambda get-function --region $R --function-name $FN >/dev/null 2>&1; then
    aws lambda update-function-code --region $R --function-name $FN --zip-file fileb://proxy.zip >/dev/null
    aws lambda wait function-updated --region $R --function-name $FN
    aws lambda update-function-configuration --region $R --function-name $FN --environment "$ENVJSON" >/dev/null
  else
    for try in 1 2 3 4; do
      aws lambda create-function --region $R --function-name $FN --runtime python3.12 \
        --handler handler.lambda_handler --timeout 6 --memory-size 128 --role $ROLE_ARN \
        --zip-file fileb://proxy.zip --environment "$ENVJSON" >/dev/null && break
      echo "create in $R failed (try $try), retrying"; sleep 8
    done
  fi
  aws lambda wait function-active-v2 --region $R --function-name $FN
  # Alexa may invoke music skills as either principal; allow both, locked to our skill id.
  for P in alexa-appkit.amazon.com alexa-connectedhome.amazon.com; do
    sid="alexa-${P%%.*}"
    aws lambda add-permission --region $R --function-name $FN --statement-id "$sid" \
      --action lambda:InvokeFunction --principal $P --event-source-token $SKILL_ID >/dev/null 2>&1 || true
  done
  echo "$R arn:aws:lambda:$R:$ACCT:function:$FN"
done
