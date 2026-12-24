#!/usr/bin/env bash
# ==============================================================================
# All-in-one script for live Ambisonics recording (Radxa Rock 4D)
# Array: 16 Fliege-Maier nodes (R=75mm, 48kHz) -> 16ch B-Format + Binaural
# ==============================================================================

set -e
cd "$(dirname "$0")"

# --- HARDWARE CONFIGURATION (Adjust according to 'arecord -l' and 'aplay -l') ---
ALSA_IN_DEV="hw:1"                      # 16-microphone input card
ALSA_OUT_DEV="hw:0"                     # Headphone output card
SAMPLE_RATE=48000
BLOCK_SIZE=512
CAL_FILE="../calibration/cal_gains.npy" # Leave empty "" if you don't have calibration yet
OUTPUT_DIR="./live_recordings"

# --- DIRECTORY AND FILE PREPARATION ---
mkdir -p "$OUTPUT_DIR"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
OUT_WAV="${OUTPUT_DIR}/take_${TIMESTAMP}_B_format_AmbiX_32f.wav"

# --- SAFE CLEANUP ON EXIT (Ctrl+C) ---
cleanup() {
    echo -e "\n🛑 Stopping recording and closing audio services..."
    [ -n "$CAPTURE_PID" ] && kill -INT "$CAPTURE_PID" 2>/dev/null || true
    sleep 0.5
    [ -n "$PYTHON_PID" ] && kill -INT "$PYTHON_PID" 2>/dev/null || true
    sleep 0.5
    [ -n "$JACK_PID" ] && kill -TERM "$JACK_PID" 2>/dev/null || true
    echo "✅ Session finished. File saved at: $OUT_WAV"
    exit 0
}
trap cleanup SIGINT SIGTERM

echo "⚡ 1. Setting CPU governor to 'performance' mode..."
echo performance | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor > /dev/null 2>&1 || true

echo "🎛️  2. Starting JACK2 server ($ALSA_IN_DEV -> $ALSA_OUT_DEV @ ${SAMPLE_RATE}Hz)..."
killall -9 jackd 2>/dev/null || true
jackd -R -P 70 -d alsa -C "$ALSA_IN_DEV" -P "$ALSA_OUT_DEV" -r "$SAMPLE_RATE" -p "$BLOCK_SIZE" -n 2 > /tmp/jackd.log 2>&1 &
JACK_PID=$!
sleep 2

# Automatically detect the 'jack' device index in Python/PortAudio
JACK_DEV_ID=$(python3 -c "
import sounddevice as sd
devs = sd.query_devices()
for i, d in enumerate(devs):
    if 'jack' in d['name'].lower() and d['max_input_channels'] >= 16:
        print(i)
        break
")

if [ -z "$JACK_DEV_ID" ]; then
    echo "❌ Error: JACK device not found in sounddevice. Check /tmp/jackd.log"
    cleanup
fi
echo "   -> JACK device detected in PortAudio with ID: $JACK_DEV_ID"

echo "🧠 3. Starting real-time Ambisonics processor (18 hybrid channels)..."
CAL_ARG=""
if [ -n "$CAL_FILE" ] && [ -f "$CAL_FILE" ]; then
    CAL_ARG="-c $CAL_FILE"
fi

python3 realtime_fliege16.py \
    --in-dev "$JACK_DEV_ID" \
    --out-dev "$JACK_DEV_ID" \
    --binaural \
    --block "$BLOCK_SIZE" \
    $CAL_ARG &
PYTHON_PID=$!
sleep 3

echo "🎧 4. Connecting binaural monitoring (channels 17-18 -> headphones)..."
jack_connect "PortAudio:out_17" "system:playback_1"
jack_connect "PortAudio:out_18" "system:playback_2"

echo "🔴 5. Starting 16-channel multitrack recording (B-Format AmbiX 32-bit float)..."
echo "   Destination file: $OUT_WAV"
echo "   >>> PRESS Ctrl+C TO STOP RECORDING <<<"
echo "=============================================================================="

# Record exclusively ports 1 to 16 (B-Format) in 32-bit float
jack_capture -c 16 -b 32 -f wav \
    -p "PortAudio:out_[1-9]" \
    -p "PortAudio:out_1[0-6]" \
    "$OUT_WAV" &
CAPTURE_PID=$!

# Keep the script active waiting for the user to press Ctrl+C
wait "$CAPTURE_PID"
cleanup
