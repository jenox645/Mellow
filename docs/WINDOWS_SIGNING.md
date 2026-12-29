# Signing the Windows files

Today Windows says "Windows protected your PC" and "Unknown publisher" when somebody starts MellowDLP's
installer, because the files aren't signed. The release workflow can sign them with a **Certum Open
Source Code Signing** certificate. It is **off** until the owner turns it on (steps below); until then
releases are built exactly as before.

## What it changes, honestly

- The publisher is a name instead of "Unknown publisher", from the first signed release.
- The blue SmartScreen warning **doesn't disappear on the first day**. Microsoft counts clean downloads
  per publisher: it says this takes several weeks and hundreds of installs. An unsigned file starts at
  zero with every version; a signed one keeps what the publisher has earned.
- No certificate removes the warning at once any more, the expensive "EV" ones included.

## Before you pay (owner)

- **Your real name becomes public.** The certificate says "Open Source Developer, <your name>", and
  everybody who opens a file's properties can read it. It can't be a nickname or "MellowDLP".
- It needs an identity document **and a utility bill in your name** (gas, electricity, water, phone).
- Certum must see from public pages that the project is yours. Put your name on your GitHub profile first.
- Check on the shop page the price, and with Certum's support that they accept your country: their
  pages don't list countries, nor how long the checks take.
- It lasts at most 459 days, then it is renewed. Certum revokes it if it signs software that is sold.

Product: [Open Source Code Signing in the cloud](https://shop.certum.eu/open-source-code-signing-on-simplysign.html)
(the **cloud / SimplySign** one: the card version can't be used from GitHub). What they ask for:
[required documents](https://support.certum.eu/en/code-signing-required-documents/).

## Turning it on (owner)

Nobody else needs, or should be given, anything from steps 2 to 4: no chat, no e-mail, not the maestro.

1. **Buy and activate.** In your Certum account: *Data security products* → *Provide the data* (you,
   the documents, `https://github.com/jenox645/Mellow`), wait for their check, then *Activate
   certificate* → *Certificate stored in the cloud*. Certum's own
   [guide with pictures](https://files.certum.eu/documents/manual_en/CS-Open_Source_Code_Signing_in_the_cloud_Certificate_activation.pdf).
2. **Keep the QR code's text.** Setting up the SimplySign phone app shows a QR code. Before (or after)
   scanning it with the app, read it with an ordinary QR reader that works offline: its text starts with
   `otpauth://totp/`. Whoever has it can log in as you, so keep it in a password manager. If the text
   starts with something else, stop here and tell the maestro only that (not the text).
3. **Make the protected place on GitHub.** Mellow → Settings → Environments → *New environment*, named
   exactly `windows-signing`. In it:
   - *Required reviewers*: yourself. Each signed release then waits for your click;
   - *Deployment branches and tags* → *Selected branches and tags*: add branch `main` and tag `v*`.
4. **Put the login in it**, under *Environment secrets* of that same page (not repository secrets):
   - `CERTUM_USER`: the e-mail address of your SimplySign account;
   - `CERTUM_OTP_URI`: the whole `otpauth://…` text.
5. **Rehearse.** Actions → Release → *Run workflow* → branch `main`, tick *Rehearsal*. Approve it when it
   asks. It signs with the real certificate and publishes nothing. Green = it works.
6. **Turn it on.** Settings → Secrets and variables → Actions → *Variables* → `WINDOWS_SIGNING` = `certum`.
   Delete that variable to go back to unsigned releases.

After the first signed release, the sentences saying the app isn't signed have to change: README.md,
SECURITY.md, `.github/release-download.md`.

If the QR text or the phone is lost or seen by somebody: remove the two secrets, reset the SimplySign
account's login with Certum, and ask them to revoke the certificate if anything was signed that isn't yours.

## How it works

- `scripts/windows_signing.py` does all of it, with Python's standard library and Microsoft's signtool.
  No third-party signing action sees the login.
- The key stays at Certum. `login` installs their SimplySign Desktop (one exact version, checked by
  SHA-256), starts it with `/autologin <account> <one-time code>`, and waits until Windows shows the
  certificate; its thumbprint goes into `MELLOW_SIGN_THUMBPRINT`. That option isn't in Certum's
  documentation: when they change it, `login` fails and **nothing is published**.
- With `MELLOW_SIGN_THUMBPRINT` set, `build_setup.py` signs in this order: our exes, then the installers
  that pack them (Inno Setup's `SignTool`, Tauri's `signCommand`: the installer, the uninstaller, the
  shell). The updater's `.sig`, `SHA256SUMS.txt` and the build provenance are made after that, over the
  signed files. Libraries from others (`_internal`) keep the signature they came with, or none.
- `check` then reads every signature the way Windows does, in the installed copy too: valid, our
  certificate, with a timestamp (a signature then outlives the certificate). Anything else stops the release.
- **Which certificate** (job `version` of release.yml): a publishing run uses Certum's when
  `WINDOWS_SIGNING` is `certum`, else none. A run that doesn't publish (pull requests) uses a throwaway
  one made on the runner, so all these steps are tested without a secret.
- The two Windows jobs sign one after the other: Certum accepts each one-time code once.
- What isn't protected: while the build runs, the certificate is usable on that runner, so a
  dependency gone bad could sign something there. The reviewer's click and the pinned dependencies are
  what stands in front of that.

A newer SimplySign Desktop: change `SIMPLYSIGN_URL` and `SIMPLYSIGN_SHA256`, then rehearse (step 5).
