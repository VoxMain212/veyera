# Veyera 1.0.0-rc.1 user guide

Veyera is a Linux desktop interface for ClamAV with English and Russian controls. Reports stay on your computer. System services, ClamAV messages and older reports may use their original language.

![English overview](light.png)

## Install

Download the `veyera-linux` artifact from a successful [Linux tests run](https://github.com/VoxMain212/veyera/actions/workflows/tests.yml) for a commit you trust. Extract it and run `sha256sum -c SHA256SUMS`. These checksums detect damaged downloads. Packages are unsigned. Use one installation method per account.

| Distribution | Install from the extracted directory |
| --- | --- |
| Arch Linux x86-64 | `sudo pacman -U ./veyera-*.pkg.tar.zst` |
| Debian 13 or Ubuntu 26.04 amd64 | `sudo apt install ./veyera-*.deb` |
| Fedora 43 x86-64 | `sudo dnf install ./veyera-*.rpm` |

For a per-user source installation, install Python 3.11+, PySide6 with Qt Quick, Qt SVG, ClamAV, libnotify, python-dbus and util-linux. Run `./install.sh` without sudo. Veyera uses a systemd user session. FreshClam and the ClamAV databases must be configured separately. On a new machine, run `sudo freshclam` if no FreshClam process is running. Enable your distribution's database updater. Use `clamscan --version` to confirm that the engine sees a recent database.

## First launch

1. Open Veyera, choose a language and theme and select **Set up protection**.
2. Run **Settings → Self-test** and read the results under **Events**. The self-test uses a harmless local signature. Optional disabled services may show a warning.
3. Choose folders in **Settings → Background scans**. On a new profile, monitoring is opt-in. The initial folder is Downloads. The background scanner only processes new writes and moves. Run an initial custom scan for existing files.
4. Use **Scan** to select a scope. A full scan runs with your permissions and excludes virtual filesystems. Inaccessible paths, limits, and incomplete results are reported separately. Use **History → Report** to review them and retry large archives.
5. Turn on **Smart scanning** and **Extended cache** to skip unchanged files in more modes. Disable smart scanning to force a fresh pass. Game mode pauses user scans. Battery pause and adaptive load are optional. To schedule a scan, select weekdays, hour and minute, then apply.

## Respond to events

Inspect the original path and signature before isolating files. **Quarantine** supports a rescan, restoration without overwriting existing files and permanent deletion. Automatic quarantine is opt-in and limited to ClamAV detections from background folder scans. Behavioral alerts, suspicious headers and custom YARA matches are for review. Bulk change alerts do not prevent writes or recover encrypted files. Maintain independent backups.

The AppImage launch option is available for ten minutes after a complete clean check. It requires the same executable file and databases. It does not sandbox software or intercept launches outside Veyera.

**Audit** checks local permissions, user process paths, changes under /etc and package metadata. Available updates depend on the local package index. Some package tools require extra privileges for complete coverage. Veyera does not elevate audit checks or automatically fix findings.

## Network and system access

The VirusTotal button opens a browser search using the selected file's SHA-256 after confirmation. The hash may identify the file. Optional daily version checks fetch only the public VERSION file from the GitHub repository. Veyera does not install downloaded code. FreshClam manages its own network requests.

System on-access blocking requires Linux fanotify, clamd, clamonacc, the clamav service account, systemd and a Polkit agent. It runs separately from game mode, with a 512 MiB file limit, and allows access on scanner errors. Review the folders before enabling it. This writes /etc/veyera-access.conf and two systemd units. Disable it before uninstalling. A running service does not guarantee coverage of every file.

## Upgrade and remove

Reinstall the updated package through your package manager or rerun the source installer. Quit the old tray process and reopen Veyera. Restart enabled user services after package upgrades. Before uninstalling, disable scheduling, monitoring, game mode and system protection. Stop and disable veyra-events.service in the user session. Keep the private state directory ~/.local/state/veyra until you have reviewed the vault. Remove the package with the same manager that installed it. For a source installation see the removal notes in [README](README.md).
