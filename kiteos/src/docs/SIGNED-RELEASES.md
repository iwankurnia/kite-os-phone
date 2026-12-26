# Signed releases

Today whoever gets into KiteOS's GitHub account can put any program on every KiteOS computer, as root: `kite-update`
trusts what is on the releases page. A signature closes that: the owner signs the list of a release's checksums with a
key that is not on GitHub, and computers install only what that list says.

**It is built and off.** `kite-update` asks for a signature when there is a public key (`*.pem`) in
`/usr/share/kite/keys/releases`, and the packages have none. Without one everything is as before.

## How it works
- `kite-packages.sha256` of a release begins with `# iwankurnia/kite-os v2026.12.20`: a list that was once good is not good
  for another release. (The Build ISO workflow writes that line; computers with an older `kite-update` skip it.)
- `kite-packages.sha256.sig` beside it holds one signature of that file, or up to four behind each other (Ed25519, 64 bytes each).
  One of them has to be by a key the computer knows.
- A release without a signature is not there yet for such a computer: it keeps offering the newest one that has one, and says
  "not signed yet" when there is none at all. A signature that is not good stops the update, and nothing is changed.

## Making the key (once, by the owner)
On your own computer, in a checkout of kite-os:

    scripts/sign-release.sh new-key ~/kite-release-key.pem

It asks for a passphrase twice. The private half is in that file: keep a copy of the file and the passphrase in a place that is
neither this computer nor GitHub (a USB stick in a drawer, a password manager). **When it is lost, no computer takes an update any
more** until somebody puts a new public key on it by hand. Making a second key at the same time (`new-key` with another
file) and keeping it elsewhere is the way out of that: a release signed with either is taken.

The public half is a new file in `packages/kite-system/usr/share/kite/keys/releases/`. Commit it: the next release carries it.

## From then on, for each release
1. Push the tag as always. The workflow puts the packages on the release.
2. When its *publish-debs* job is done (about 15 minutes), sign it:

       scripts/sign-release.sh release v2026.12.21 ~/kite-release-key.pem

   It downloads the packages, checks them against the list, shows what it is about to vouch for, signs and uploads the signature.
   The packages were built by GitHub: a signature says that you published this release, not that GitHub built it honestly.
3. Computers with the public key take it from that moment. **A release that is not signed reaches none of them.** The first
   release to carry the key needs no signature for the computers that have no key yet, but sign it, too: a computer that has just installed it asks for one
   when it repairs a package or adds an extra.

`scripts/sign-release.sh check FOLDER v2026.12.21` looks at downloaded files the way a computer does.

## Changing the key
Make the new one with `new-key`, commit its public half beside the old one, and sign releases with both
(`... release TAG OLD.pem NEW.pem`) for as long as computers may still have a release from before it. Then delete the old
public half.

What a computer cannot do any more once it has a key: go back over the internet to a release from before signing
(`--previous` from its own cache still works), or add an extra from one.
