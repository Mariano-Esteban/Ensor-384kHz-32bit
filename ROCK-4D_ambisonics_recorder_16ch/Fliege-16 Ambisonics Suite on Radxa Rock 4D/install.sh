#!/usr/bin/env bash
# ==============================================================================
# Automated Environment Setup for Fliege-16 Ambisonics Suite (Radxa Rock 4D)
# Installs system audio dependencies, configures real-time audio permissions,
# creates a Python virtual environment, and installs required packages.
# ==============================================================================

set -e
cd "$(dirname "$0")"

echo "=============================================================================="
echo "🚀 Setting up Fliege-16 Ambisonics Suite on Radxa Rock 4D / Linux"
echo "=============================================================================="

# 1. System Packages (JACK2, ALSA, C libraries, Python venv)
echo ""
echo "📦 1. Installing system audio tools and native C libraries..."
sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y \
    jackd2 \
    jack-tools \
    jack-capture \
    alsa-utils \
    libsndfile1 \
    libportaudio2 \
    python3 \
    python3-pip \
    python3-venv

# 2. Configure Real-Time Audio Limits for JACK2
echo ""
echo "⚡ 2. Configuring real-time audio permissions (@audio group)..."
sudo usermod -aG audio "$USER" || true

if [ ! -f /etc/security/limits.d/audio.conf ]; then
    echo "   -> Creating /etc/security/limits.d/audio.conf for low-latency scheduling..."
    sudo tee /etc/security/limits.d/audio.conf > /dev/null << 'EOF'
@audio   -  rtprio     95
@audio   -  memlock    unlimited
EOF
else
    echo "   -> Real-time audio limits already configured."
fi

# 3. Create Python Virtual Environment & Install Dependencies
echo ""
echo "🐍 3. Creating Python virtual environment (.venv) and installing dependencies..."
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi

source .venv/bin/activate
pip install --upgrade pip wheel setuptools
pip install -r requirements.txt

# 4. Set Script Permissions & Directory Scaffolding
echo ""
echo "🔧 4. Setting executable permissions and verifying folder structure..."
mkdir -p calibration live/live_recordings
[ -f "live/record_ambisonics.sh" ] && chmod +x live/record_ambisonics.sh

echo ""
echo "=============================================================================="
echo "✅ Installation complete!"
echo ""
echo "Next steps:"
echo "  1. Log out and log back in (or reboot) so '@audio' real-time permissions take effect."
echo "  2. Activate the virtual environment before running scripts:"
echo "       source .venv/bin/activate"
echo "  3. Check your ALSA sound cards with 'arecord -l' and 'aplay -l', then update"
echo "     ALSA_IN_DEV and ALSA_OUT_DEV inside 'live/record_ambisonics.sh'."
echo "=============================================================================="
