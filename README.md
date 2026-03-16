# student-ticket-notifier

A small AWS project that checks the UConn student basketball ticket page on a schedule and emails you when the page changes.

What it does:
- logs into the ticket site
- checks the current event list
- keeps track of the last counts it saw
- emails you on first run, on changes, and on login failures

The repo has two parts:
- `scripts/`: local scripts used while figuring out the site
- `infra/`: the actual AWS Lambda + Terraform setup

## Setup

1. Verify an email address in Amazon SES.
   Use the same address for sending and receiving if you want the simplest setup.

2. Create your local Terraform vars file.

```bash
cp infra/example.tfvars infra/terraform.tfvars
```

3. Fill in `infra/terraform.tfvars`.
   Add:
   - your UConn login email
   - your UConn login password
   - the sender email for SES
   - the recipient email you want notifications sent to

4. Deploy it:

```bash
cd infra
terraform init
terraform apply -var-file=terraform.tfvars
```

5. Watch for the first email.
   The first successful run sends a baseline email with the current event list.

6. Leave it alone and wait.
   When the ticket page changes, it will email you.
