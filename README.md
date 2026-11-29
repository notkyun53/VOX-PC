# VOX PC — ESP32-WROOM + Groq + Render

## What this starter includes

- ESP32-WROOM-32 Arduino firmware
- INMP441 I2S recording (16 kHz mono PCM WAV)
- Wi-Fi upload to Render
- Groq Whisper Large V3 transcription
- Groq Qwen 3.8 27B JSON intent/action planning
- Groq Orpheus English TTS
- MAX98357A I2S audio playback
- OLED status/subtitles
- HijelHID_BLEKeyboard as the **only PC-control transport**
- Fallback prompt `What is photosynthesis?` if captured audio is silent/too short

## Important limits

1. This is a first implementation baseline, not a claim of hardware-tested firmware. Compile and test in stages.
2. Bluetooth HID sends keyboard/media input. It cannot read the Windows screen or confirm that an app actually opened.
3. The Qwen action planner is restricted to safe keyboard sequences. It deliberately does not issue shutdown, delete, terminal, install, or message-send actions.
4. TTS is limited to 200 characters per Orpheus request.
5. Render Free services can spin down when idle, so the first request after inactivity can be slow.
6. `WiFiClientSecure.setInsecure()` encrypts the connection but skips certificate verification. For production, pin/validate the Render certificate or implement a CA certificate.
7. `API_BASE_URL` cannot be finalized until the Render service is created. Do not leave the example URL in the flashed firmware.

## Hardware pins

| Part | Pin | ESP32-WROOM |
|---|---|---:|
| INMP441 SD | SD | GPIO32 |
| INMP441 SCK | SCK | GPIO33 |
| INMP441 WS | WS | GPIO25 |
| INMP441 L/R | L/R | GND |
| INMP441 VDD | VDD | 3.3V |
| INMP441 GND | GND | GND |
| SSD1306 | SDA | GPIO21 |
| SSD1306 | SCL | GPIO22 |
| SSD1306 | VCC | 3.3V |
| SSD1306 | GND | GND |
| PTT | one terminal | GPIO27 |
| PTT | other terminal | GND |
| MAX98357A | DIN | GPIO26 |
| MAX98357A | BCLK | GPIO18 |
| MAX98357A | LRC | GPIO19 |
| MAX98357A | VIN | 5V |
| MAX98357A | GND | GND |
| Speaker | OUT+ / OUT- | MAX98357A only |

All grounds must be common. Never connect speaker outputs to ESP32 pins.

## Arduino IDE setup

Board: **ESP32 Dev Module** (ESP32-WROOM-32).

Install:
- ESP32 by Espressif Systems **3.3.7 or newer**
- HijelHID_BLEKeyboard
- NimBLE-Arduino **2.3.8 or newer**
- ArduinoJson **7.x**
- Adafruit GFX Library
- Adafruit SSD1306

Open `esp32/VOX_PC/VOX_PC.ino`.

Edit these constants at the top:
- `WIFI_SSID`
- `WIFI_PASSWORD`
- `API_BASE_URL`

The BLE keyboard name is `VOX PC`. Remove any old `VOX PC` pairing from Windows before first pairing after changing the HID descriptor/name. Pair it from Windows Bluetooth settings.

## Render deployment

1. Create a GitHub repository and upload this project folder.
2. In Render, create a **Web Service** from that repository.
3. Set Root Directory to `render_backend`.
4. Build command: `pip install -r requirements.txt`
5. Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
6. Add environment variables:
   - `GROQ_API_KEY` = your Groq API key
   - `WHISPER_MODEL` = `whisper-large-v3`
   - `GROQ_MODEL` = `qwen/qwen3.8-27b`
   - `TTS_MODEL` = `canopylabs/orpheus-v1-english`
   - `TTS_VOICE` = `hannah`
7. Deploy. Test `https://YOUR-SERVICE.onrender.com/health`.
8. Copy the real service URL into `API_BASE_URL` in the ESP32 sketch.

The included `render.yaml` is an optional Blueprint definition. If using it, verify the root directory and build/start commands in the Render dashboard.

## API routes

- `GET /health` — health and model IDs
- `POST /api/voice` — raw `audio/wav` request body
- `POST /api/text` — JSON `{"text":"..."}`
- `POST /api/tts` — JSON `{"text":"..."}`, returns raw signed 16-bit little-endian mono PCM; sample rate is in `X-Sample-Rate`

## Audio / Wi-Fi notes

- The firmware captures up to 6 seconds per PTT press. Release the button to send early.
- The microphone is configured for 16 kHz, 32-bit I2S receive and converts samples to 16-bit WAV.
- The silence detector is deliberately basic. Adjust `SILENCE_RMS_LIMIT` after checking Serial output and your microphone gain/noise.
- The firmware uses I2S0 for the INMP441 and I2S1 for the MAX98357A.
- Wi-Fi scanning is done at boot and can briefly interrupt BLE. The firmware does not scan continuously.
- If the INMP441 channel is silent, verify L/R is grounded and try changing `I2S_CHANNEL_FMT_ONLY_LEFT` to `I2S_CHANNEL_FMT_ONLY_RIGHT` if your module's L/R wiring is opposite.

## First test sequence

1. Flash firmware and open Serial Monitor at 115200.
2. Pair Windows with `VOX PC`.
3. Confirm OLED says WiFi connected and BLE connected.
4. Press PTT and say: "Open Notepad."
5. Confirm Whisper transcript appears and Notepad receives the key sequence.
6. Ask: "What is photosynthesis?"
7. Confirm the answer appears on OLED and audio plays through MAX98357A.

## Troubleshooting

- `502`: check Groq API key, model availability, and account access.
- TTS error: check Orpheus model availability and voice `hannah`.
- No BLE keyboard: remove old Windows pairing, power-cycle ESP32, pair again.
- No mic audio: check 3.3V, common ground, L/R, I2S pins and channel selection.
- No speaker output: confirm MAX98357A VIN, common ground, I2S wiring, and speaker impedance/power rating.
