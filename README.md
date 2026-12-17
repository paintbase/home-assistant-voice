# Home Assistant Voice Preview Edition

Development repository for Home Assistant voice automation, self-hosted voice services, and Voice Preview Edition firmware. A normal Git clone includes the imported source, and changes to it are tracked in this repository.

[Local Voice](local_voice/) handles common requests, varied follow-up questions and sign-offs through Smart Listening and Wyoming. Its setup guide includes a 60-second conversation window, private network settings and silent tests.

| Source | Where to start |
| --- | --- |
| [Official Voice PE firmware](upstream/voice-pe-firmware/) | `home-assistant-voice.yaml` for the device configuration and `esphome/components/voice_kit/` for the hardware component. |
| [Voice Incubator](upstream/voice-incubator/) | The experimental backend for local voice commands, follow-up questions, and Home Assistant actions. The README describes how to try it with stock firmware over Wyoming. |
| [Voice Incubator firmware](upstream/voice-incubator-firmware/) | Companion device firmware for features including speaker recognition and intercom. |
| [Voice Incubator integration](upstream/voice-incubator-integration/) | Home Assistant integration and user guide for the Incubator backend. |
| [Pivot Firmware](upstream/pivot-firmware/) | Rotary dial controls, button handling, and LED ring feedback. |
| [Open Voice PE](upstream/open-voice-pe/) | The `v3-stock-package/` examples layer custom wake words and room-speaker replies onto upstream firmware. |
| [Smart Listening](upstream/smart-listening/) | The v0.6.3 Home Assistant integration and [ESPHome package](upstream/smart-listening/esphome/smart-listening.yaml) for name-based requests and follow-ups. The package targets Voice PE firmware 26.9.0. |
| [Direct WebSocket firmware](upstream/direct-websocket-firmware/) | The `esphome/components/va_client/` component is a reference for bidirectional audio streaming to a custom server. Its example backend uses OpenAI Realtime. |
| [Home LLM](upstream/home-llm/) | Home Assistant conversation integration for connecting Assist to a local model or OpenAI-compatible endpoint. |

Each directory under `upstream/` starts from the GitHub commit recorded in [the source manifest](upstream/sources.json). The original licence files are included with each project. When importing a newer revision, review the upstream changes alongside any local edits and update the manifest in the same commit.

Use Voice Incubator over Wyoming or Home LLM to prototype server-side behaviour with the stock device. Use the official firmware as the base for changes to the controls or audio transport. The checked-out upstream revisions are development references. Select a released firmware version for a device baseline and check each project's licence when reusing code.

## Smart Listening reference configuration

For the ESPHome package combination, copy [the Smart Listening package](upstream/smart-listening/esphome/smart-listening.yaml) to `packages/smart-listening.yaml` relative to the device YAML. Include it after the stock Voice PE package:

```yaml
packages:
  voice_pe: github://esphome/home-assistant-voice-pe/home-assistant-voice.yaml@26.9.0
  smart_listening: !include packages/smart-listening.yaml
```

The [Smart Listening integration](upstream/smart-listening/custom_components/smart_listening/) handles speech addressed to the assistant. Set the follow-up window and classifier in the integration options. The release defaults to 20 seconds. A 30-second window is configured there, separately from the ESPHome package.
