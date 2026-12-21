# Morpheus — approved-email autopilot

Morpheus now supports **opt-in SMTP delivery of individually reviewed outreach proposals**. This is not a bulk cold-email harvester. It never automatically determines that marketing to a lead is lawful.

## Getting started

1. Prepare the lead and manually verify its business contact address and lawful basis for email.
2. In Morpheus select the lead; choose **Sačuvaj proveru** after your own review, create the outreach draft and click **Odobri za izvoz**. This existing approval flag also authorizes queue eligibility for email sending **only when you later enable AUTO EMAIL**.
3. Configure an SMTP account with permission to send messages. On Windows use your own account and provider-approved authentication (typically an app-specific password where supported). Do not commit a password into GitHub or share it with others.
4. To configure the environment variables from PowerShell for the current session, *replace placeholders with values from your own provider*:

```powershell
$env:MORPHEUS_SMTP_HOST = "smtp.gmail.com"
$env:MORPHEUS_SMTP_PORT = "587"
$env:MORPHEUS_SMTP_USER = "your-sender@example.com"
$env:MORPHEUS_SMTP_PASSWORD = "<your SMTP app-specific password>"
$env:MORPHEUS_FROM_EMAIL = "your-sender@example.com"
./Morpheus.exe
```

For Gmail, SMTP password authentication may require a Google app password on an eligible account with 2-Step Verification. Some Google Workspace administrators disable this method. This application does not yet use Gmail OAuth or the ChatGPT Gmail connector: they are separate authorizations. If your provider requires OAuth, the SMTP integration will not work until a supported authentication method is added.

5. Start with the **Pošalji 1 odobrenu** control to test a single already approved message. Use a test recipient you control and verify your Sent folder.
6. To enable ongoing delivery while the app is open, turn on **AUTO EMAIL (approved only)** and confirm the dialog. Turning the toggle off stops further new attempts.

## Hard limits and protections

- Only approved drafts with a separately manually verified contact basis, a valid address and no opt-out flag are considered.
- Maximum **10 attempts per UTC day** and **60 seconds minimum** between attempts, even after restarting.
- At most one new message per UI cycle (75 seconds following success; 5-minute checks otherwise).
- Send attempts are recorded in local SQLite *before* SMTP delivery to prevent repeated sends after a crash. After an ambiguous network error, the message is marked `needs_review` and is **not retried automatically**.
- The UI never stores SMTP passwords in SQLite. Passwords are supplied by the launch environment, and there is no embedded account credential in the packaged EXE.
- The SMTP provider accepting a message is not confirmation of delivery or a positive response; check the mailbox.
- Closing the Morpheus window stops the local auto-dispatch loop. No cloud or unattended daemon is installed.
- Morpheus does not inspect the incoming mailbox or detect interested replies yet; respond and arrange calls manually.
- Public OpenStreetMap without a website tag is **not proof** that a business lacks a website. Verify before outreach.
- Respect recipient opt-outs and applicable rules on unsolicited commercial messages. The existing **Ne kontaktirati** flag suppresses future sending.

## Testing

```powershell
python -m unittest discover -s tests -v
python -m compileall -q .
```

The automated tests simulate SMTP and do **not** send email.
