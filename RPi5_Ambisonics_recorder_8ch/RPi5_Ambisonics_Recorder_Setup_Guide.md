# Ambisonics Recorder Setup Guide: Raspberry Pi 5 (Kernel 6.18.65) + Ensor 16-Channels

Step-by-step setup procedure for preparing a Raspberry Pi 5 board to work with the **"Ensor-16-Channels"** audio recorder board.

---

## 1. Required Components

* Raspberry Pi 5 with a CR2032 battery for the Real-Time Clock (RTC)
* Official Raspberry Pi power supply
* Genuine 32 GB (or larger) microSD card + USB microSD card reader
* USB Flash Drive (64 GB or larger)
* Computer with an internet connection running Windows or Linux
* The `Ambisonics_recorder_8ch.zip` archive downloaded from GitHub

---

## 2. Format the USB Flash Drive as exFAT

This operation can be performed easily on Windows or on Linux as follows:

```bash
sudo mkfs.exfat -n LABEL /dev/sdXn
```

In our case (check `/dev/sdXn` first using `sudo fdisk -l`):

```bash
sudo fdisk -l
sudo mkfs.exfat -n Ensor384 /dev/sda1
```

### From a Linux or Windows computer:
1. Download the `Ambisonics_recorder_8ch.zip` archive, which contains the `Ensor` directory and the audio configuration file `ambisonics.conf`.
2. Extract `Ambisonics_recorder_8ch.zip` and copy both `ambisonics.conf` and the `Ensor` directory to the root of the USB flash drive.
3. Connect the USB flash drive to the Raspberry Pi and power on the system.
   * The recording configuration file (`ambisonics.conf`) stays on the USB flash drive.
   * The `Ensor` directory will be copied later to `/home/ensor/`.

---

## 3. Install Raspberry Pi OS (64-bit)

Install **Raspberry Pi OS (64-bit) with Desktop** (a port of Debian Trixie with the Raspberry Pi Desktop) for Raspberry Pi 5:

* Use **Raspberry Pi Imager** to configure the username, password, and enable the SSH server:
  * **Username**: `ensor`
  * **Password**: `********` (any password of your choice)
* *Tip*: On Windows, you can use **PuTTY** to connect and run commands over SSH on the Raspberry Pi.

---

## 4. Connect Hardware & Boot

Connect the **"Ensor_16-Channels"** board to the Raspberry Pi 5, connect the Pi to the internet via an Ethernet cable, and power on the system.

---

## 5. Update the Operating System

```bash
sudo apt update
sudo apt full-upgrade
```

---

## 6. Install Required Packages

```bash
sudo apt install -y alsa-utils libsndfile1 python3-numpy python3-scipy python3-soundfile python3-smbus2 i2c-tools
```

---

## 7. Configure `raspi-config`

Run `sudo raspi-config` and enable the following options:

* **Console Autologin**: `1 System Options` → `S6 Auto Login`
* **SSH**: `3 Interface Options` → `I1 SSH`
* **I2C**: `3 Interface Options` → `I5 I2C`
* **Expand Filesystem**: `6 Advanced Options` → `A1 Expand Filesystem`

Reboot the system to apply changes:

```bash
sudo reboot
```

---

## 8. Verify the USB Flash Drive Device

Connect the USB flash drive (64 GB or larger) to the Raspberry Pi 5 and check its partition identifier:

```bash
sudo fdisk -l
# Expected output example: /dev/sda1
```

---

## 9. Auto-Mount the USB Flash Drive at Boot

The USB flash drive will be mounted at `/media/ensor/Ensor384`.

1. **Create the mount point and set full permissions:**
   ```bash
   sudo mkdir -p /media/ensor/Ensor384
   sudo chmod -R 777 /media/ensor/Ensor384
   ```

2. **Find the UUID of the USB drive:**
   ```bash
   sudo blkid
   # Example output:
   # /dev/sda1: LABEL="Ensor384" UUID="481F-E200" BLOCK_SIZE="512" TYPE="exfat" PARTUUID="018144e3-01"
   ```

3. **Add the entry to `/etc/fstab`:**
   ```bash
   sudo nano /etc/fstab
   ```
   Add the following line (replacing `481F-E200` with your drive's actual UUID):
   ```text
   UUID=481F-E200 /media/ensor/Ensor384 exfat defaults,nofail,x-systemd.device-timeout=10,uid=1000,gid=1000,umask=000 0 0
   ```

4. **Test the `/etc/fstab` configuration and reboot:**
   ```bash
   sudo mount -a
   sudo systemctl daemon-reload
   sudo reboot
   ```
   Verify after rebooting that the USB flash drive is properly mounted at `/media/ensor/Ensor384`.

---

## 10. Copy the `Ensor` Folder to `/home/ensor/`

Copy the `Ensor` directory from the USB flash drive to `/home/ensor/` (keeping `ambisonics.conf` on the USB drive):

```bash
cp -dr /media/ensor/Ensor384/Ensor /home/ensor/
```

Once copied, you can optionally remove the `Ensor` folder from the USB flash drive:

```bash
rm -dr /media/ensor/Ensor384/Ensor
```

*(Optional)* To support files larger than 4 GB on exFAT if needed:

```bash
sudo apt install -y exfat-fuse
```

---

## 11. Install the I2S Device Tree Overlay (`.dtbo`)

In `/home/ensor/Ensor/dts_master/`, you will find the Device Tree source and compiled overlay files for each sample rate:

* `i2s0_2ch_48kHz_32bit_master.dts` / `.dtbo`
* `i2s0_2ch_96kHz_32bit_master.dts` / `.dtbo`
* `i2s0_2ch_192kHz_32bit_master.dts` / `.dtbo`
* `i2s0_2ch_384kHz_32bit_master.dts` / `.dtbo`

*(If you need to recompile a `.dts` file manually)*:
```bash
sudo dtc -@ -H epapr -O dtb -o i2s0_2ch_48kHz_32bit_master.dtbo -Wno-unit_address_vs_reg i2s0_2ch_48kHz_32bit_master.dts
```

Copy the compiled overlay file (e.g., for 48 kHz / 32-bit) to `/boot/firmware/overlays/`:

```bash
sudo cp /home/ensor/Ensor/dts_master/i2s0_2ch_48kHz_32bit_master.dtbo /boot/firmware/overlays/
```

---

## 12. Edit `/boot/firmware/config.txt`

```bash
sudo nano /boot/firmware/config.txt
```

Add or update the following lines to enable I2C, set GPIO 4 high, load the I2S overlay, and disable onboard audio, Wi-Fi, and Bluetooth (to minimize electrical noise and power consumption):

```ini
dtparam=i2c=on
gpio=4=op,dh
dtoverlay=i2s0_2ch_48kHz_32bit_master.dtbo

# Disable default onboard audio cards
#dtparam=audio=on

# Disable Wi-Fi and Bluetooth to reduce noise and power consumption
dtoverlay=disable-wifi
dtoverlay=disable-bt
```

---

## 13. Reboot and Verify the Audio Capture Card

Reboot the Raspberry Pi and verify that the sound card is detected:

```bash
sudo reboot
arecord -l
```

Expected output:
```text
ensor@Ensor384:~ \$ arecord -l
**** List of CAPTURE Hardware Devices ****
card 2: i2sEnsor16ch [i2s-Ensor-16ch], device 1: 1f000a0000.i2s-dir-hifi dir-hifi-1 [1f000a0000.i2s-dir-hifi dir-hifi-1]
  Subdevices: 1/1
  Subdevice #0: subdevice #0
```

At boot, the system assigns **card 2, device 1** (`hw:2,1` or `hw:i2sEnsor16ch,1`). Make sure `alsa_device` in `/media/ensor/Ensor384/ambisonics.conf` matches this device:

```bash
nano /media/ensor/Ensor384/ambisonics.conf
```
```ini
alsa_device = hw:i2sEnsor16ch,1
```

---

## 14. Test Recording at 48 kHz / 32-bit

* **Recorder script path**: `/home/ensor/Ensor/ambisonics_recorder_8ch.py`
* **Configuration file path**: `/media/ensor/Ensor384/ambisonics.conf`

By default, recording is disabled until `recorder = yes` is set in `ambisonics.conf`. Edit the configuration file:

```bash
nano /media/ensor/Ensor384/ambisonics.conf
```

```ini
[RECORDING]
# Enable or disable recording on boot (yes / no)
recorder = no

# Total session duration in seconds (0 = record continuously until stopped)
# Example for 6 hours: 21600
duration = 20

# Split recording into chunks of N seconds (0 = single file)
# Recommended: 600 (10 minutes, ~921 MB per 8ch/48kHz/32-bit file)
segment_seconds = 0

# ALSA capture device
alsa_device = hw:i2sEnsor16ch,1

# Sampling rate in Hz
sample_rate = 48000

[ACOUSTICS]
max_gain_db = 18.0
highpass_hz = 45.0
sphere_radius = 0.025891

# PGA gain for the 8 channels. Valid range: 0 dB to 42 dB
channel_1 = 36
channel_2 = 36
channel_3 = 36
channel_4 = 36
channel_5 = 36
channel_6 = 36
channel_7 = 36
channel_8 = 36

[OUTPUT]
generate_b_format = true
generate_binaural = true

[ALARM]
# Daily automatic wake-up time (HH:MM format)
POWER_ON_TIME = 23:45
```

Run a manual test using `sudo` (use `--no-shutdown` during testing to prevent the Pi from powering off afterward):

```bash
sudo python3 /home/ensor/Ensor/ambisonics_recorder_8ch.py --no-shutdown
```

---

## 15. Enable Automatic Recording at Boot (`systemd`)

To make `ambisonics_recorder_8ch.py` run automatically on startup according to `ambisonics.conf`, create a `systemd` service:

```bash
sudo nano /etc/systemd/system/ambisonics-recorder.service
```

```ini
[Unit]
Description=8-MEMS Ambisonics Recorder (A-Format, B-Format, and Binaural)
After=sound.target local-fs.target media-ensor-Ensor384.mount
RequiresMountsFor=/media/ensor/Ensor384

[Service]
Type=simple
User=root
Group=audio
WorkingDirectory=/home/ensor/Ensor
ExecStartPre=/bin/sleep 3
ExecStartPre=/usr/bin/python3 -u /home/ensor/Ensor/tlv320_conf.py
ExecStart=/usr/bin/python3 -u /home/ensor/Ensor/ambisonics_recorder_8ch.py
KillSignal=SIGINT
TimeoutStopSec=300
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Enable the service to start on boot:

```bash
sudo systemctl daemon-reload
sudo systemctl enable ambisonics-recorder.service
```

### Useful Service Commands:
```bash
sudo systemctl start ambisonics-recorder.service
sudo systemctl stop ambisonics-recorder.service
sudo systemctl status ambisonics-recorder.service
```

---

## 16. Configure RTC Wake-Up & Low-Power Halt

The `[ALARM]` section in `ambisonics.conf` defines the daily wake-up time (`POWER_ON_TIME = 01:04`) so the Raspberry Pi 5 boots on schedule, completes the recording, and shuts down to conserve battery power.

* A coin-cell battery must be installed in the Raspberry Pi 5 RTC connector to preserve time when main power is disconnected.
* The RPi 5 supports non-rechargeable **CR2032** batteries as well as rechargeable **LIR2032** or **ML2020** cells (rechargeable batteries require enabling trickle charging in the bootloader).

To configure the Raspberry Pi 5 bootloader for low-power halt mode and RTC wake-up with a CR2032 battery, edit the EEPROM configuration:

```bash
sudo -E rpi-eeprom-config --edit
```

Add or modify the following lines:

```ini
POWER_OFF_ON_HALT=1
WAKE_ON_GPIO=0
```

Reboot to apply the bootloader changes:

```bash
sudo reboot
```

---

## 17. Schedule a Specific Wake-Up Time

`/sys/class/rtc/rtc0/wakealarm` expects a Unix epoch timestamp in seconds.

### Manual RTC Test (Example: Tonight at 23:30):
```bash
echo 0 | sudo tee /sys/class/rtc/rtc0/wakealarm
echo \$(date -d "today 23:30" +%s) | sudo tee /sys/class/rtc/rtc0/wakealarm
```

Verify that the alarm is registered:
```bash
cat /proc/driver/rtc | grep alrm

# Example output:
# alrm_time       : 22:30:00
# alrm_date       : 2026-12-13
# alrm_pending    : no
```
*(Note: The hardware RTC always stores alarm times in **UTC**.)*

### Automatic Daily Schedule via `ambisonics.conf`:
The recorder reads `POWER_ON_TIME` (in local time) from `[ALARM]` and programs the next daily boot automatically.

To change the scheduled wake-up time without recording immediately:
1. Edit `ambisonics.conf` and set the new time:
   ```bash
   nano /media/ensor/Ensor384/ambisonics.conf
   ```
   ```ini
   [ALARM]
   POWER_ON_TIME = 04:00
   ```
2. Run the script once with the `--alarm` flag:
   ```bash
   sudo python3 /home/ensor/Ensor/ambisonics_recorder_8ch.py --alarm
   ```

---

## 18. Create a Full SD Card Backup Image

* **From a Linux PC:**
  ```bash
  sudo dd if=/dev/sdX of=/path/to/backup.img bs=1M status=progress
  ```
* **Directly from the Raspberry Pi (saving to the USB drive):**
  ```bash
  sudo dd if=/dev/mmcblk0 of=/media/ensor/Ensor384/raspbian.img bs=1M status=progress
  ```
---

## 19. Quick Automated Setup (`setup.sh`)

To automate the Raspberry Pi 5 system setup (dependencies, I2C, USB auto-mount in `/etc/fstab`, I2S overlay installation, `systemd` service, and RTC bootloader EEPROM settings), use the included `setup.sh` script:

1. Download Ambisonics_recorder_8ch.zip

ensor@Ensor384:~ $ curl -L -o Ambisonics_recorder_8ch.zip  "https://github.com/Mariano-Esteban/Ensor-384kHz-32bit/blob/main/RPi5_Ambisonics_recorder_8ch/Ambisonics_recorder_8ch.zip?raw=true"

2.  `unzip Ambisonics_recorder_8ch.zip`

3.   `chmod +x /home/ensor/Ensor/*.*`

4. On a freshly installed Raspberry Pi 5 (with the USB flash drive connected at `/dev/sda1`), run:
   ```bash
   sudo bash setup.sh
   ```
   *(If the USB flash drive appears under a different device name, such as `/dev/sdb1`, pass it as an argument: `sudo bash setup.sh /dev/sdb1`).*
5. Once finished, reboot the system to apply kernel overlays and EEPROM settings:
   ```bash
   sudo reboot
   ```


