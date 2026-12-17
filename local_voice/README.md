# Local Voice

A small English-language conversation service for [Smart Listening 0.6.3](../upstream/smart-listening/). Home Assistant sends text to the service over [Wyoming](https://www.home-assistant.io/integrations/wyoming/). The existing speech recognition, timers, audio output and satellite firmware stay in place.

## Behaviour

- A named request can start a conversation. In speech mode, Smart Listening checks for a name or an active follow-up before sending a request here. The button and typed Assist sessions already indicate intent and can skip this check.
- Clocks, calendar dates, basic arithmetic, explicit room lights and sign-offs use local rules. Home Assistant resolves room lights through its normal exposed-entity permissions. The service never calls device APIs. Room names must be listed explicitly.
- The invitation varies, using each phrase once before reshuffling. A thank-you or a complete decline gets a short farewell. Smart Listening supplies the last reply to the classifier, which rejects nameless follow-ups after that farewell. “Stop” and “Never mind” close silently.
- Common timer commands skip model inference. Smart Listening still resolves durations and runs the native timer action on the requesting satellite. “Don't cancel my timer” preserves it, and “Wait a minute” does not pause a timer. Named timers and more complex phrasing still use the local model.
- Unclear speech and general questions go to an existing [local Ollama](https://github.com/ollama/ollama) model. The model has no home-control tools. Unhandled controls use Smart Listening’s backup agent via a Wyoming error, which can show up as a warning. The backup gets the original text. Commands outside the local rules may need phrasing that the built-in assistant recognises.
- Per-device context lasts up to 60 seconds from the reply. Speaker playback can consume some of that time. The app keeps one turn in memory and writes no transcripts. Home Assistant and the model host have their own logging settings.

## Design choices

| Project reviewed | What applies here |
| --- | --- |
| [Smart Listening](../upstream/smart-listening/) | Keep name checks, echo filtering and the follow-up deadline on Home Assistant. Recognise complete sign-offs such as “Thanks heaps” locally. “Thanks, can you tell me the time?” still contains a request. |
| [Voice Incubator](../upstream/voice-incubator/) | Handle frequent questions before calling a language model. Keep the existing satellite and speaker routing. The Incubator stack is experimental. |
| [JARVIS AIO](https://github.com/sam3gp8/jarvis-aio) | Its broader vision, memory and dashboard features would add another assistant stack. None is needed for deciding whether to continue a short exchange. |
| [Home Assistant local voice options](https://www.home-assistant.io/voice_control/voice_remote_local_assistant/) | Keep Whisper for open-ended speech. A closed set of sentences limits follow-up questions. The text service can run separately from speech recognition. |

The service uses its own English rules and the Wyoming library. Native timers and the built-in fallback return their own wording. They bypass the invitation formatter. A missing first word is a capture problem. The classifier deliberately does not infer an address from a bare device command when the conversation has ended.

## Run

Use Python 3.13 or newer and an existing local Ollama instance on loopback port 11434. Install a local model before starting. The default is `qwen2.5:7b`. Run from the repository root, substituting trusted private addresses, assistant spellings and exact Home Assistant areas.

```sh
python3 -m venv local_voice/.venv
local_voice/.venv/bin/python -m pip install -r local_voice/requirements.txt
local_voice/.venv/bin/python -m local_voice.server \
  --bind "$VOICE_HOST" --ha "$HOME_ASSISTANT_HOST" \
  --names 'Nova,Novah' --rooms 'Study,Kitchen'
```

Optional `--ac-rooms 'Study,Den'` enables on/off requests for exposed climate entities named “Study Air Conditioner” and “Den Air Conditioner”. Use unique names. A request without a room prompts for one. The choice is valid for the next turn on the same device within 60 seconds. A sign-off cancels it. Home Assistant resolves the target and checks voice access.

Both addresses default to loopback. Use only on a trusted LAN. The listeners restrict clients to these two addresses and use plaintext without a password. Keep the ports private. The service host must be awake and reachable. A sleeping model host may cause timeouts and interrupt follow-ups.

1. Add the server under **Settings → Devices & services → Wyoming Protocol → Add service** on TCP port 11436.
2. In **Smart Listening**, select **Local Voice** as the conversation agent and **Home Assistant** as backup. Use the same names in the same order as `--names`. The assistant introduces itself using the first name. Add alternate spellings only when you hear the speech recogniser getting the name wrong. Use a 12-second agent timeout.
3. Select the OpenAI-compatible classifier, use `http://<voice-host>:11437/v1` and the local model name. Leave the API key empty. Keep device timers enabled. The classifier implements the Smart Listening prompt format, not a general chat API.
4. Set the follow-up window to 60 seconds. Disable **Keep listening after every answer**. The satellite’s Smart Listening speech detector starts subsequent runs. Forced listening can reopen the microphone after a farewell.
5. Keep the pipeline conversation agent set to **Smart Listening**. Disable **Prefer handling commands locally** on this pipeline so nameless room speech goes through the name and follow-up checks.

For rollback, restore the previous agent, classifier URL and listening options in Smart Listening before removing the Wyoming entry and stopping the service. The original speech pipeline and voice provider are independent of this server.

## Optional room speaker

[The announcement script](announcement.yaml) queues a command chime and a spoken reply on one [Music Assistant player](https://www.home-assistant.io/actions/music_assistant.play_announcement/). Save a separate script per room and replace `media_player.example` with that room’s player. Check any existing speaker groups first. A group may be audible in other rooms.

Send the chime URL in the `url` field on an accepted command, then send the generated speech URL to the same script. Use a single source for each cue. Calling from ESPHome requires permission to perform Home Assistant actions. Keep the two calls independent so speech can arrive while the cue is queued. The script only routes the audio sent to it. Disable duplicate output on the satellite separately if necessary.

When the answer arrives within 750 ms, the script asks Music Assistant to play the chime and reply together. For a longer wait the chime plays first. An idle script receiving just a reply plays it directly. The example assumes one conversation per player and a reachable chime URL. For offline playback, serve the audio locally and update the URL in both the script and the sender. The silent test uses an isolated Home Assistant instance and a simulated player.

## Verification

Run the service tests with `python -m pytest local_voice/tests`. The bridge test requires a Home Assistant test environment and uses a loopback socket with a mock device handler. See [test dependencies](requirements-test.txt). The core service also runs without Home Assistant installed.

Test the physical satellite separately. Say “Nova, what time is it?”, wait for the reply, then ask “What time is it in China?” without a name. End with “No, Nova, all good.” Verify that another nameless question is ignored, a new named request is accepted and the reply plays only in the intended room. Check a follow-up near the deadline using the Assist timestamps. A typed request cannot check microphone pickup, the chime or the speaker.
