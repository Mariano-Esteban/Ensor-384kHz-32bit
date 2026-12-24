# Setup Guide: Radxa ROCK 4D for the "Ensor-16_Channels" Audio Recorder

---

## 1. Required Components

* Radxa ROCK 4D board
* CR2032 battery with wires and connector for the Real-Time Clock (RTC)
* Original Radxa power supply with USB-C cable
* Operating system image: `radxa-rk3576_bookworm_kde_r6.output_512.img.xz`
* RJ45 Ethernet cable
* HDMI-to-HDMI cable
* Wireless keyboard with integrated mouse/touchpad
* High-quality genuine 32GB (or larger) microSD card
* USB microSD card reader/writer
* USB 3.0 flash drive (64GB or larger)
* A computer running Ubuntu Linux with an internet connection
* "Ensor-16_Channels" audio recorder board
* The `rock-4d_ambisonics_recorder_16ch.zip` archive downloaded from GitHub

---

## 2. Format the USB 3.0 Flash Drive as exFAT

You can format the USB drive easily on Windows or on Linux using the following commands:

```bash
sudo mkfs.exfat -n LABEL /dev/sdXn
```

First, check your device identifier (`/dev/sdXn`):

```bash
sudo fdisk -l
```

Format the partition with the label `Ensor384` (replace `/dev/sda1` with your actual partition):

```bash
sudo mkfs.exfat -n Ensor384 /dev/sda1
```

### Copy Files to the USB Flash Drive

From a Linux or Windows computer:

1. Download `rock-4d_ambisonics_recorder_16ch.zip` from GitHub (it contains the `Ensor` directory and the configuration file `rock-4d_ambisonics.conf`).
2. Extract `rock-4d_ambisonics_recorder_16ch.zip` and copy both `rock-4d_ambisonics.conf` and the `Ensor` directory onto the root of the USB flash drive.
3. Connect the USB flash drive to the ROCK 4D board later when instructed.

The USB drive will hold the recording configuration file (`rock-4d_ambisonics.conf`) and the `Ensor` folder (which will later be copied to `/home/rock/`).

---

## 3. Flash the Operating System onto the microSD Card

Use **balenaEtcher** on Linux (or Windows/macOS) to flash `radxa-rk3576_bookworm_kde_r6.output_512.img.xz` onto the microSD card.

* **Default username:** `rock`
* **Default password:** `rock`

Once flashing finishes, two configuration files become accessible on the boot partition:
* `before.txt`
* `config.txt`

---

## 4. Enable SSH Before First Boot (`before.txt`)

Edit `before.txt` (*Radxa First Boot Configuration*) to enable the SSH service, which is disabled by default. Comment out the `disable_service ssh` line by adding a `#` in front of it:

```text
# Disable services
# Command:
#   disable_service <systemd unit name>
#
#disable_service ssh
disable_service smbd
disable_service nmbd
```

1. Insert the microSD card into the Radxa ROCK 4D and make sure it is properly seated.
2. Connect the HDMI cable (if using a monitor).
3. Connect the USB-C power cable.
4. Plug the power supply into the mains outlet.

---

## 5. Find the IP Address of the Radxa ROCK 4D

Boot the system with a keyboard and monitor connected, open a terminal, and check the assigned IP address:

```bash
ip a
```

Alternatively, from your Ubuntu computer, scan your local network using `nmap`:

```bash
sudo apt update
sudo apt install nmap
nmap -sn 192.168.0.0/24
```

Example output:
```text
Starting Nmap 7.80 ( https://nmap.org ) at 2024-08-23 19:14 CEST
Nmap scan report for 192.168.0.1
Host is up (0.0025s latency).
Nmap scan report for radxa-rock-4d (192.168.0.52)
Host is up (0.0039s latency).
Nmap done: 256 IP addresses (2 hosts up) scanned in 4.34 seconds
```

Use this IP address to connect via SSH.

---

## 6. Connect via SSH Using PuTTY (or Terminal)

Install **PuTTY** on your Ubuntu computer to send commands via SSH to the ROCK 4D:

```bash
sudo apt install putty
```

*(Tip: You can copy commands from this guide and paste them directly into the PuTTY console using the middle mouse button).*

If the SSH service did not start automatically, enable it from a local terminal on the ROCK 4D:

```bash
sudo systemctl start ssh
sudo systemctl enable ssh
sudo reboot
```
---

## 7. Update the Operating System

Run the Radxa configuration utility:

```bash
sudo rsetup
```

Navigate to:
`System` -> `System Update`

---

## 8. Disable System Sleep / Hibernate

Run `rsetup` again:

```bash
sudo rsetup
```

Navigate to:
`System` -> `Sleep / Hibernate Control` -> `Disable Sleep / Hibernate`

---

## 9. Check the exFAT USB Drive Partition

Plug in the USB flash drive and list block devices:

```bash
sudo fdisk -l
```

* When booting from **microSD**, the USB drive is typically `/dev/sda1`.
* When booting from **UFS**, the USB drive is typically `/dev/sdd1`.

---

## 10. Auto-Mount the USB Drive at Boot (`/etc/fstab`)

The USB drive stores all audio recordings and will be mounted at `/media/rock/Ensor384`.

1. Create the mount directory and set full permissions:
   ```bash
   sudo mkdir -p /media/rock/Ensor384
   sudo chmod -R 777 /media/rock/Ensor384
   ```

2. Check mounted devices and find the **UUID** of your USB partition (replace `/dev/sdX1` with your actual partition, e.g., `/dev/sda1`):
   ```bash
   lsblk
   lsblk -dno UUID /dev/sdX1
   ```
   Example output: `7A91-9CB9`

3. Open `/etc/fstab`:
   ```bash
   sudo nano /etc/fstab
   ```

4. Add the following line at the end of `/etc/fstab` (replacing `Your UUID` with your actual UUID):
   ```text
   UUID="Your UUID"	/media/rock/Ensor384	auto	auto,user,rw,umask=000,nofail,x-systemd.device-timeout=10	0	0
   ```
   Example:
   ```text
   UUID="7A91-9CB9"	/media/rock/Ensor384	auto	auto,user,rw,umask=000,nofail,x-systemd.device-timeout=10	0	0
   ```

5. Test the `/etc/fstab` configuration and reboot:
   ```bash
   sudo mount -a
   sudo systemctl daemon-reload
   sudo reboot
   ```

6. Verify that the USB drive mounted properly:
   ```bash
   ls /media/rock/Ensor384
   ```

---

## 11. Copy the `Ensor` Folder to `/home/rock/`

Copy the `Ensor` folder from the USB drive into `/home/rock/`:

```bash
cp -dr /media/rock/Ensor384/Ensor /home/rock/
```

*(Optional)* Once copied, you may delete the `Ensor` folder from the USB flash drive:

```bash
rm -dr /media/rock/Ensor384/Ensor
```

---

## 12. Install `libgpiod` and Python Bindings

```bash
sudo apt update
sudo apt install gpiod libgpiod-dev python3-libgpiod
```

---

## 13. Install `smbus2`

```bash
sudo apt install python3-smbus2
```

---

## 14. Load the Device Tree Overlay (`tdm.dts`)

Run `rsetup` to install the custom Device Tree overlay for the 16-channel Ensor audio board:

```bash
sudo rsetup
```

Navigate to:
`Overlays` -> `Install 3rd party overlay` -> `/home/rock/Ensor/dts_master/tdm_16ch_rock-4d_master.dts`

Reboot the system to apply the overlay:

```bash
sudo reboot
```

---

## 15. Verify the Audio Capture Device (`sai2tdm16master`)

After rebooting, verify that the 16-channel TDM sound card is detected as **card 2, device 0**:

```bash
arecord -l
```

Expected output:
```text
**** List of CAPTURE Hardware Devices ****
card 0: rockchipes8388 [rockchip-es8388], device 0: dailink-multicodecs ES8323 HiFi-0 [dailink-multicodecs ES8323 HiFi-0]
  Subdevices: 1/1
  Subdevice #0: subdevice #0
card 1: rockchiphdmi0 [rockchip-hdmi0], device 0: rockchip-hdmi0 i2s-hifi-0 [rockchip-hdmi0 i2s-hifi-0]
  Subdevices: 1/1
  Subdevice #0: subdevice #0
card 2: sai2tdm16master [sai2-tdm16-master], device 0: 2a620000.sai-dummy_codec dummy_codec-0 [2a620000.sai-dummy_codec dummy_codec-0]
  Subdevices: 1/1
  Subdevice #0: subdevice #0
```
---

## 16. Test 16-Channel Audio Recording (48 kHz / 32-bit)

The recording script is located at `/home/rock/Ensor/rock-4d_ambisonics_recorder_16ch.py`, and its configuration file is located at `/media/rock/Ensor384/rock-4d_ambisonics.conf`.

Inspect or edit the configuration file:

```bash
nano /media/rock/Ensor384/rock-4d_ambisonics.conf
```

Default configuration structure:
```ini
[RECORDING]
# Enable or disable recording on boot (yes / no)
recorder = no

# Total session duration in seconds (0 = record continuously until stopped)
duration = 10

# Split recording into chunks of N seconds (0 = single file)
segment_seconds = 0

# ALSA capture device identified by card name
alsa_device = hw:CARD=sai2tdm16master,DEV=0

sample_rate = 48000

[ACOUSTICS]
i2c_bus = 8
max_gain_db = 18.0
highpass_hz = 45.0
sphere_radius = 0.075

# Individual PGA gain for the 16 channels (4 x TLV320ADC6140). Valid range: 0 to 42 dB
channel_1 = 36
channel_2 = 36
channel_3 = 36
channel_4 = 36
channel_5 = 36
channel_6 = 36
channel_7 = 36
channel_8 = 36
channel_9 = 36
channel_10 = 36
channel_11 = 36
channel_12 = 36
channel_13 = 36
channel_14 = 36
channel_15 = 36
channel_16 = 36

[OUTPUT]
generate_b_format = true
generate_binaural = true

[ALARM]
# Daily automatic wake-up time (HH:MM format)
POWER_ON_TIME = 16:00
```

### Run a 10-Second Test Recording

1. Edit `/media/rock/Ensor384/rock-4d_ambisonics.conf` and enable recording:
   ```ini
   [RECORDING]
   recorder = yes
   duration = 10
   ```

2. Run the recording script manually:
   ```bash
   python3 /home/rock/Ensor/rock-4d_ambisonics_recorder_16ch.py
   ```

---

## 17. Configure Automatic Recording at Boot (`systemd`)

Create the systemd service file:

```bash
sudo nano /etc/systemd/system/rock-4d_ambisonics_recorder.service
```

Paste the following configuration:

```ini
[Unit]
Description=Autonomous 16-Channel Ambisonics Field Recorder (Radxa Rock-4D)
After=local-fs.target sound.target udisks2.service
Wants=sound.target
RequiresMountsFor=/media/rock/Ensor384

[Service]
Type=oneshot
User=rock
Group=audio
WorkingDirectory=/home/rock/Ensor

# Sync system clock from hardware RTC as root before starting
ExecStartPre=+/usr/sbin/hwclock -s -f /dev/rtc0
ExecStartPre=/bin/sleep 3

ExecStart=/usr/bin/python3 -u /home/rock/Ensor/rock-4d_ambisonics_recorder_16ch.py
KillSignal=SIGINT
TimeoutStopSec=30
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

Enable the service so it runs automatically at boot:

```bash
sudo systemctl daemon-reload
sudo systemctl enable rock-4d_ambisonics_recorder.service
```

---

## 18. Allow Passwordless `sudo` for Background Power & Mount Commands

Open `visudo`:

```bash
sudo visudo
```

Add the following line at the end of the file so the `rock` user can unmount/mount the USB drive, set the RTC wakealarm, and reboot without a password prompt:

```text
rock ALL=(ALL) NOPASSWD: /usr/bin/umount, /usr/bin/mount, /usr/sbin/rtcwake, /usr/sbin/reboot
```

---

## 19. Schedule Daily Automatic Recordings via RTC Alarm

When launched with the `--alarm` flag, the script schedules the hardware RTC wake-up alarm and puts the system into low-power suspend mode (`mem`). At the scheduled time, the system wakes up, completes the recording session, schedules the next day's alarm, and goes back to sleep.

### Example: Record for 1 Hour Every Day at 07:00 (Split into 10-Minute Files)

1. Edit `/media/rock/Ensor384/rock-4d_ambisonics.conf`:
   ```ini
   [RECORDING]
   # Enable or disable recording on boot (yes / no)
   recorder = yes

   # Total session duration in seconds (3600 s = 1 hour)
   duration = 3600

   # Split recording into chunks of N seconds (600 s = 10 minutes -> 6 files total)
   segment_seconds = 600

   [ALARM]
   # Daily automatic wake-up time (HH:MM format)
   POWER_ON_TIME = 07:00
   ```

2. Run the recorder with the `--alarm` argument to arm the RTC and enter sleep mode:
   ```bash
   python3 /home/rock/Ensor/rock-4d_ambisonics_recorder_16ch.py --alarm
   ```

---

## 20. Create a Backup Image of the microSD Card

### From a Linux PC
```bash
sudo dd if=/dev/sdX of=/path/to/backup.img bs=4M status=progress
```

### Directly from the ROCK 4D to the USB Drive

1. Identify the microSD device name:
   ```bash
   sudo fdisk -l
   ```
   Example output:
   ```text
   Disk /dev/mmcblk1: 7.4 GiB, 7948206080 bytes, 15523840 sectors
   Units: sectors of 1 * 512 = 512 bytes
   Sector size (logical/physical): 512 bytes / 512 bytes
   I/O size (minimum/optimal): 512 bytes / 512 bytes
   Disklabel type: gpt
   Disk identifier: 3B224E8F-6BA8-4923-AB39-B84CF5D0E668
   ```

2. Clone the microSD card directly onto the USB drive:
   ```bash
   sudo dd if=/dev/mmcblk1 of=/media/rock/Ensor384/rock-4d_ambisonics_recorder_16ch.img bs=4M status=progress
   ```

