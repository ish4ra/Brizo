# Keys for Brizo's updates

Brizo installs an update only if it is signed with the key of its own channel. This folder holds
the **public** half of those keys, as certificates. They are built into the browser. The private
half never belongs into this repository, a chat, a log or a build artifact.

| File | Meaning |
| --- | --- |
| `beta.der` | Certificate for the `beta` channel, made by the project owner on 2026-12-25. RSA-4096, valid until 2046-12-20, SHA-256 `22b15219c1cb130b671e3ff2784e455c8ea65c564a8674ed75e342af529e48f8` |
| `stable.der` | Certificate for the `stable` channel, with a key of its own. Needed later |
| `<channel>-next.der` | Optional second certificate, to replace a key without losing anybody (below) |

A build for a channel stops with an error while the certificate of that channel is missing. Test
builds need no key: they have no updater.

## Make the key for the beta channel (once, about 10 minutes)

Only the project owner should do this, on their own computer.

**1. Make the key.** Open the Terminal on a Mac and paste this line. (Git Bash on Windows works too, after
`export MSYS_NO_PATHCONV=1`. Otherwise it takes the name in the line for a folder.)

```bash
(umask 077 && mkdir ~/brizo-update-key && cd ~/brizo-update-key && openssl req -x509 -newkey rsa:4096 -sha384 -nodes -days 7300 -subj "/CN=Brizo Beta updates 1" -keyout beta-private-key.pem -outform DER -out beta.der && ls -l)
```

It makes a folder `brizo-update-key` in your home folder with two files, and lists them at the end. It never replaces
a key: if the folder exists already, it stops with "File exists".
- `beta-private-key.pem` is the **private key**. Never send, upload or commit it. Its only other
  place is the GitHub secret of step 2.
- `beta.der` is the certificate. It is public.

**2. Give the private key to GitHub**, where only a release on `main` can use it:
1. On GitHub, open **Settings > Environments > New environment**, and call it `beta`.
2. Under **Deployment branches and tags**, choose **Selected branches and tags**, then add the
   branch `main`. Without this, a workflow on any branch could read the key.
3. Under **Environment secrets**, choose **Add environment secret**. The name is
   `BRIZO_MAR_SIGNING_KEY`. For the value, copy the whole file with this command and paste it (in
   Git Bash on Windows, write `clip` instead of `pbcopy`):

```bash
pbcopy < ~/brizo-update-key/beta-private-key.pem
```

Then empty the clipboard:

```bash
pbcopy < /dev/null
```

Optional, for more safety: tick **Required reviewers** in the same environment and add yourself. GitHub then asks
you each time before a workflow can read the key: at the start of a release, and after its builds.

**3. Put `beta.der` into this folder.** On the GitHub page of this folder, choose **Add file >
Upload files**, drop `beta.der` there, and commit it to a new branch with a pull request, or to one that is
already open. Check twice that it is not the `.pem` file. The certificate has to be on `main` before the first Beta.

**4. Keep a copy of the private key** in a safe place that is not this computer, such as a password
manager. GitHub never shows a secret again.

Then start **Actions > Brizo Beta release > Run workflow** on `main`. The switch **rehearsal** is on at first:
the workflow checks that the secret and the certificate belong together, tries all steps without the
long compile, and publishes nothing. When that is green, start it again with the switch off.

## Replace a key

An installed browser trusts two certificates: `beta.der` and, if it exists, `beta-next.der`.
1. Rename the folder of the old key, make a new key as above, and add its certificate as `beta-next.der`.
2. Publish a release, still signed with the old key. After it, browsers trust both keys.
3. Rename `beta-next.der` to `beta.der`, change the secret to the new private key, and publish. A
   browser that skipped the release of step 2 cannot install this one, and has to be downloaded
   again by hand. So leave some weeks between the two.

**If the private key is lost**, nobody can sign updates for the browsers that are installed. Their
users have to download a new version by hand once. **If it is stolen**, replace it as above, at once.
The thief would also need write access to this repository, because installed browsers look for
updates only there.

## What is checked, and by whom

- Installed browsers read `<channel>/<platform>.xml` on the branch `updates` of this repository. That
  file is not signed. It can only point to an update file.
- The updater program checks the update file before it uses anything from it: signed with the key of
  its own channel (RSA-4096, SHA-384, over the whole file), made for its own channel, and not older
  than itself. This is Firefox's own updater. `--enable-unverified-updates`, which would switch the
  check off, is never used.
- A release is published only after the real updater has refused several wrong update files, and
  installed the right one, on macOS and on Windows (`prove_update.py`).
- The signature says that the holder of the key made the update. It is not a certificate from Apple
  or Microsoft, so a first installation still shows their warnings.
