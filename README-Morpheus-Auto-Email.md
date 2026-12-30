# Morpheus — approved-email autopilot

Morpheus now supports **opt-in SMTP delivery of individually reviewed outreach proposals**. This is not a bulk cold-email harvester. It never automatically determines that marketing to a lead is lawful.

## Confirming exactly what was sent

For **Pošalji 1 odobrenu**, Morpheus displays the full approved
recipient, subject and message body **before** sending. A confirmation
dialog asks whether to submit it. After the attempt, a result dialog
shows provider acceptance or an uncertain/failed result.

Use the fixed upper toolbar button **ISTORIJA PORUKA** to inspect
previous attempts: recipient, UTC attempt and acceptance timestamps,
state, subject, and **the exact body snapshot** from that attempt. For
successful Gmail API sends the response **Gmail Message ID** is stored
and shown. SMTP sends have no Gmail API ID, and older attempts made
before this version may not have a body snapshot.

**PRIHVAĆENO** means Gmail API or SMTP server accepted the message; it
does not prove delivery to the recipient's inbox, that the message was
opened, or that the recipient is interested. Uncertain attempts remain
**PROVERITI** and are not automatically retried.

## Google OAuth2: Gmail API sending without App Password (recommended)

This build supports Google OAuth2 sign-in through your normal browser. The
app requests only `https://www.googleapis.com/auth/gmail.send` and uses
the Gmail API to send; no SMTP password, inbox read or full-mail scope.

**One-time Google Cloud project setup is required; Google will not allow
an arbitrary unpublished desktop app to sign in without an OAuth client.**

1. Visit [Google Cloud Console](https://console.cloud.google.com/), create
   or select your own project. Enable the **Gmail API**.
2. In **Google Auth Platform** configure Branding and Audience (external
   testing for a personal consumer Gmail account). Add
   `neodesignserbia@gmail.com` as a test user when the app is in Testing.
3. Under Clients create an **OAuth Client ID**, application type
   **Desktop app**; download its JSON configuration file to your PC.
   Do **not** upload OAuth files, access tokens or refresh tokens to GitHub.
4. Install the new Windows EXE, open **EMAIL SETTINGS**,
   verify the email address, then click **Poveži Google OAuth2**.
   Select the downloaded Desktop OAuth JSON. Your default browser opens
   the Google consent screen; choose the matching Gmail account and
   explicitly approve Gmail sending.
5. Morpheus encrypts the OAuth refresh token and associated client
   metadata using Windows user-scoped DPAPI. The Google API token is
   refreshed automatically when necessary. The App Password field is
   **not needed** for Gmail OAuth.
6. First use **Pošalji 1 odobrenu** on a controlled, approved test address,
   check Sent and the recipient Inbox. Enable AUTO EMAIL only after
   confirming the test.

Google verification requirements vary with OAuth app status and scope;
in Testing, authorization may expire and Google may require you to
reconnect. Other users may require verification before broader public
release. OAuth does not bypass Gmail quotas, anti-spam policy, or legal
consent requirements for commercial messages.

If OAuth is connected, Morpheus **does not fall back** to SMTP after an
OAuth or Gmail API failure. Disconnecting Google removes the local
OAuth vault; to revoke Google-side access also use your Google Account's
third-party connection settings. Existing optional SMTP mode remains
available for other providers.

## Legacy SMTP settings (optional)

Open the top-right **EMAIL SETTINGS** button in Morpheus.
The Gmail defaults are provided as a starting point: `smtp.gmail.com`,
port `587` (STARTTLS), your own sending address, and a provider-issued
**Google App Password** where the Google account permits this.

Click **Sačuvaj** to store account settings. The app password is encrypted
with **Windows DPAPI**, bound to your signed-in Windows profile, and cannot
be read merely from the saved JSON file. The credentials remain on your
PC, not in the repository or in a GitHub artifact. Opening the app by
double-click retains access to this saved account. Use **Ukloni podešavanja**
to delete locally stored data. Never enter your main Google password.

The client uses certificate-validated TLS with minimum TLS 1.2 and accepts
only ports 465 (implicit TLS) or 587 (STARTTLS). Provider errors are recorded
by exception class only, to avoid leaking potentially sensitive details.

**Limitations:** This is **not OAuth2**. Gmail OAuth2 requires configuring
and authorizing a Google OAuth application; that is a separate feature.
Windows DPAPI does not protect against malware already running under
your Windows login, and the credential store is machine/profile specific.
Your provider may also reject app-password authentication. SMTP acceptance
does not prove inbox delivery.

If you previously launched Morpheus with `MORPHEUS_SMTP_*` environment
variables, those take priority over the saved settings. Launch the EXE
normally (without those variables) to use the Email Settings vault.

## Getting started

1. Prepare the lead and manually verify its business contact address and lawful basis for email.
2. In Morpheus select the lead; choose **Sačuvaj proveru** after your own review, create the outreach draft and click **Odobri za izvoz**. This existing approval flag also authorizes queue eligibility for email sending **only when you later enable AUTO EMAIL**.
3. Recommended: set the SMTP account via **EMAIL SETTINGS** and Windows DPAPI; alternatively use environment variables for a single session. Do not commit secrets or share them.
4. To configure the environment variables from PowerShell for the current session, *replace placeholders with values from your own provider*:

```powershell
$env:MORPHEUS_SMTP_HOST = "smtp.gmail.com"
$env:MORPHEUS_SMTP_PORT = "587"
$env:MORPHEUS_SMTP_USER = "your-sender@example.com"
$secure = Read-Host "Google App Password" -AsSecureString
$env:MORPHEUS_SMTP_PASSWORD = [System.Net.NetworkCredential]::new("", $secure).Password.Replace(" ", "")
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
- The UI never stores SMTP passwords in SQLite. The Windows settings panel stores DPAPI-encrypted ciphertext under the current Windows profile; alternatively passwords can be supplied through a temporary launch environment. There is no embedded account credential in the packaged EXE.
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
