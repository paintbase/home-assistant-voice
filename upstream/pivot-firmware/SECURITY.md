# Security Policy

## Scope

Pivot firmware runs on your local network via the ESPHome API. It does not introduce any cloud services, telemetry, or outbound network connections beyond what is already present in the stock Home Assistant Voice PE firmware.

## Over-the-air (OTA) updates

Both the API connection and OTA updates are authenticated with the device's
`api_encryption_key`:

- **API:** encrypted with the key.
- **OTA:** every upload must be encrypted with the same key. The device
  refuses unencrypted uploads, so there is no separate password to set, guess
  or leak.

The key is **required**. ESPHome refuses to build without a valid one, so
there is no usable default. Use a unique key for each device and keep it
secret: anyone holding it can control the device and replace its firmware.

### Changing the key

A device only accepts an update encrypted with the key it already has, so
installing with a new key is refused. Changing a device's key means flashing
it over USB. Home Assistant then asks for the new key.

### If you lose the key

Without the `api_encryption_key`, the device must be re-flashed over USB.
Keep the key somewhere that survives a machine rebuild.

See [ESPHome's Security Best Practices](https://esphome.io/guides/security_best_practices/),
which recommends a unique API key per device.

## Reporting a vulnerability

If you discover a security vulnerability in Pivot firmware, please **do not open a public issue**. Instead, report it privately by emailing the maintainer (contact via GitHub profile) or using [GitHub's private vulnerability reporting](https://github.com/alistairmerritt/pivot-firmware/security/advisories/new).

Include:
- A description of the vulnerability
- Steps to reproduce or proof of concept
- Any relevant firmware version or ESPHome version details

You will receive a response as soon as reasonably possible. Confirmed vulnerabilities will be addressed in a patch release, and the reporter will be credited (unless anonymity is requested).

## Supported versions

Only the latest release of Pivot firmware is maintained.
