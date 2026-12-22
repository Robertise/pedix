# Chat usage limits

The chat calls a paid model, so the API limits how much one person, and all visitors together, can use it.
Emergency messages are never refused.

## How a message is checked

`backend/api/middleware/usage_guard.py` runs before any model call, for `/api/chat/register` and `/api/chat/message`:

1. Not signed in: `401`.
2. The ontology emergency screen (rules only, no model) finds an emergency: admitted and not counted.
3. A limit is reached: `429` with the scope and the time to try again. Otherwise the message is counted and runs.

| Setting (`.env`) | Default | Counts |
|---|---|---|
| `CHAT_LIMIT_PER_MINUTE` | 6 | one user, sliding minute |
| `CHAT_LIMIT_USER_DAY` | 40 | one user, per day |
| `CHAT_LIMIT_SESSION` | 30 | one chat session |
| `CHAT_LIMIT_GLOBAL_DAY` | 200 | all users together, per day: the ceiling on Bedrock spend |

One user can also have only one answer running at a time. Days follow UTC, so they reset at 07:00 in Vietnam.
Restart the backend after changing a value. `CHAT_LIMIT_GLOBAL_DAY=0` pauses the chat for everything except emergencies.

Daily counters are in the DynamoDB table `pedix_usage`. If the table is missing or unreachable, the backend logs an
error and counts in memory, so the limits still hold but restart from zero when the backend restarts.

## Server setup (once)

### 1. Create the table, before deploying the new backend

The EC2 role may read and write `pedix_*` tables but not create them. In AWS CloudShell, with your own account:

```bash
aws dynamodb create-table --region ap-southeast-1 --table-name pedix_usage --attribute-definitions AttributeName=usage_key,AttributeType=S --key-schema AttributeName=usage_key,KeyType=HASH --billing-mode PAY_PER_REQUEST
aws dynamodb wait table-exists --region ap-southeast-1 --table-name pedix_usage
aws dynamodb update-time-to-live --region ap-southeast-1 --table-name pedix_usage --time-to-live-specification "Enabled=true,AttributeName=ttl"
```

### 2. Accept port 80 from CloudFront only

Today port 80 accepts any address, so a caller can skip CloudFront and invent a client IP.

1. EC2 console, instance, Security tab, `pedix-ec2-sg`, Edit inbound rules.
2. Add a rule: HTTP, port 80, source = prefix list `com.amazonaws.global.cloudfront.origin-facing`. Save.
3. Open the site and send one message. It must still work.
4. Delete the old port 80 rule with source `0.0.0.0/0` (and `::/0` if present). Check the site again.

If AWS refuses step 2 because of the rule limit: this list counts as 55 rules and the default limit is 60 per group.
Put the rule in a new security group and attach that group to the instance as well.
To undo, add HTTP port 80 from `0.0.0.0/0` again.

### 3. Limit requests per IP in Nginx, after step 2

This protects every endpoint, including sign-in. First look at the current configuration (read only):

```bash
sudo nginx -T 2>/dev/null | grep -n -E "server_name|location|limit_req|real_ip|proxy_set_header"
```

If it already shows `limit_req` or `real_ip`, stop and compare before adding this file:

```bash
sudo tee /etc/nginx/conf.d/pedix_limits.conf > /dev/null <<'EOF'
# Port 80 is reachable from CloudFront only, so the last X-Forwarded-For entry is the visitor's address.
set_real_ip_from 0.0.0.0/0;
real_ip_header X-Forwarded-For;
limit_req_zone $binary_remote_addr zone=pedix_ip:10m rate=60r/m;
limit_req zone=pedix_ip burst=30 nodelay;
limit_req_status 429;
EOF
sudo nginx -t
sudo systemctl reload nginx
```

Reload only if `nginx -t` says the test is successful. To undo, delete the file and reload.
Do not use this file while port 80 is open to everyone: a direct caller could then fake the address.

### 4. Budget alert

AWS console, Billing and Cost Management, Budgets: a monthly cost budget with email alerts at 50, 80 and 100 percent.
This only warns; the limits above are what stop the spending.

## Check after deploying

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://d2bx3usq72976a.cloudfront.net/api/chat/register -H "Content-Type: application/json" -d '{"session_id":"limit-check","message":"hello"}'
```

It must print `401`. No model is called. Then sign in on the site and send one normal message.
