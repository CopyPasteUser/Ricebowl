//! Read-only UPower-compatible kernel supply fallback for native panel power.
//! Only the fixed Linux sysfs root is opened at runtime; no new daemon, D-Bus
//! watcher, arbitrary recipe paths, or privileged operation is introduced.

use std::{fs, path::Path};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PowerStatus {
    NotPresent,
    Unknown,
    Battery { percent: u8, charging: bool },
}

impl PowerStatus {
    pub fn current() -> Self {
        Self::read(Path::new("/sys/class/power_supply"))
    }

    /// Desktops and VMs have no system battery: show no battery item at all
    /// rather than a misleading "N/A" (LX5).
    pub fn hides_item(&self) -> bool {
        matches!(self, Self::NotPresent)
    }

    pub fn label(&self) -> String {
        match self {
            Self::NotPresent => crate::ui_language::t("N/A").into(),
            Self::Unknown => crate::ui_language::t("BAT ?").into(),
            Self::Battery { percent, charging } if *charging => format!("{percent}%+"),
            Self::Battery { percent, .. } => format!("{percent}%"),
        }
    }

    fn read(root: &Path) -> Self {
        let Ok(entries) = fs::read_dir(root) else {
            return Self::Unknown;
        };
        let mut count = 0_u64;
        let mut total = 0_u64;
        let mut charging = false;
        let mut invalid = false;
        for entry in entries.flatten() {
            let path = entry.path();
            // LX5: `scope=Device` is a peripheral (mouse, headset, pen,
            // gamepad), never the laptop battery the taskbar reports.
            if !is_system_battery(&path) {
                continue;
            }
            count += 1;
            charging |= matches!(
                read_trimmed(&path.join("status")).as_deref(),
                Some("Charging")
            );
            match read_trimmed(&path.join("capacity")).and_then(|data| data.parse::<u8>().ok()) {
                Some(value) if value <= 100 => total += u64::from(value),
                _ => invalid = true,
            }
        }
        if count == 0 {
            return Self::NotPresent;
        }
        if invalid {
            return Self::Unknown;
        }
        Self::Battery {
            percent: ((total + count / 2) / count) as u8,
            charging,
        }
    }
}

fn is_system_battery(path: &Path) -> bool {
    read_trimmed(&path.join("type")).as_deref() == Some("Battery")
        && read_trimmed(&path.join("present")).as_deref() != Some("0")
        && read_trimmed(&path.join("scope")).as_deref() != Some("Device")
}

/// Charge state of the laptop battery as the kernel reports it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ChargeState {
    Charging,
    Discharging,
    Full,
    NotCharging,
    Unknown,
}

impl ChargeState {
    pub fn label(self) -> &'static str {
        match self {
            Self::Charging => crate::ui_language::t("Charging"),
            Self::Discharging => crate::ui_language::t("Discharging"),
            Self::Full => crate::ui_language::t("Fully charged"),
            Self::NotCharging => crate::ui_language::t("Not charging"),
            Self::Unknown => crate::ui_language::t("Unknown"),
        }
    }
}

/// What the XP power popup shows, read only from the fixed sysfs root.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Detail {
    pub percent: u8,
    pub state: ChargeState,
    /// Minutes until empty (discharging) or full (charging); `None` when the
    /// firmware reports no usable rate. Never estimated from the percentage.
    pub minutes: Option<u32>,
}

/// Time to empty/full from one kernel reading (`now`, `full`, `rate` share a
/// unit family: uWh/uW or uAh/uA). A zero or missing rate has no estimate.
pub fn minutes_remaining(state: ChargeState, now: u64, full: u64, rate: u64) -> Option<u32> {
    if rate == 0 {
        return None;
    }
    let units = match state {
        ChargeState::Discharging => now,
        ChargeState::Charging => full.saturating_sub(now),
        _ => return None,
    };
    let minutes = units.saturating_mul(60) / rate;
    // More than two days is a sensor artefact (rate near zero), not a time.
    (minutes <= 48 * 60).then_some(minutes as u32)
}

impl Detail {
    pub fn current() -> Option<Self> {
        Self::read(Path::new("/sys/class/power_supply"))
    }

    pub fn read(root: &Path) -> Option<Self> {
        let PowerStatus::Battery { percent, .. } = PowerStatus::read(root) else {
            return None;
        };
        let (mut charging, mut discharging, mut full, mut other) = (false, false, 0, 0);
        let (mut energy, mut charge) = ((0_u64, 0_u64, 0_u64), (0_u64, 0_u64, 0_u64));
        let (mut energy_ok, mut charge_ok) = (true, true);
        for entry in fs::read_dir(root).ok()?.flatten() {
            let path = entry.path();
            if !is_system_battery(&path) {
                continue;
            }
            match read_trimmed(&path.join("status")).as_deref() {
                Some("Charging") => charging = true,
                Some("Discharging") => discharging = true,
                Some("Full") => full += 1,
                Some("Not charging") => other += 1,
                _ => {}
            }
            let number = |name: &str| read_trimmed(&path.join(name))?.parse::<u64>().ok();
            match (
                number("energy_now"),
                number("energy_full"),
                number("power_now"),
            ) {
                (Some(a), Some(b), Some(c)) => {
                    energy = (energy.0 + a, energy.1 + b, energy.2 + c);
                }
                _ => energy_ok = false,
            }
            match (
                number("charge_now"),
                number("charge_full"),
                number("current_now"),
            ) {
                (Some(a), Some(b), Some(c)) => {
                    charge = (charge.0 + a, charge.1 + b, charge.2 + c);
                }
                _ => charge_ok = false,
            }
        }
        let state = if charging {
            ChargeState::Charging
        } else if discharging {
            ChargeState::Discharging
        } else if full > 0 && other == 0 {
            ChargeState::Full
        } else if other > 0 || full > 0 {
            ChargeState::NotCharging
        } else {
            ChargeState::Unknown
        };
        let family = if energy_ok {
            Some(energy)
        } else if charge_ok {
            Some(charge)
        } else {
            None
        };
        Some(Self {
            percent,
            state,
            minutes: family.and_then(|(now, max, rate)| minutes_remaining(state, now, max, rate)),
        })
    }
}

fn read_trimmed(path: &Path) -> Option<String> {
    let content = fs::read_to_string(path).ok()?;
    (content.len() <= 80).then(|| content.trim().to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn temp_supply() -> PathBuf {
        let root = std::env::temp_dir().join(format!(
            "riceplate-power-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&root).unwrap();
        root
    }

    fn add(root: &Path, id: &str, kind: &str, capacity: &str, status: &str) {
        let directory = root.join(id);
        fs::create_dir(&directory).unwrap();
        fs::write(directory.join("type"), kind).unwrap();
        fs::write(directory.join("capacity"), capacity).unwrap();
        fs::write(directory.join("status"), status).unwrap();
    }

    #[test]
    fn reads_real_kernel_contract_without_assuming_battery_exists() {
        let root = temp_supply();
        assert_eq!(PowerStatus::read(&root), PowerStatus::NotPresent);
        add(&root, "AC", "Mains", "100", "Charging");
        assert_eq!(PowerStatus::read(&root), PowerStatus::NotPresent);
        add(&root, "BAT0", "Battery", "59", "Discharging");
        assert_eq!(PowerStatus::read(&root).label(), "59%");
        add(&root, "BAT1", "Battery", "81", "Charging");
        assert_eq!(PowerStatus::read(&root).label(), "70%+");
        fs::write(root.join("BAT1/capacity"), "999").unwrap();
        assert_eq!(PowerStatus::read(&root), PowerStatus::Unknown);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn disconnected_supply_and_invalid_root_do_not_fabricate_charge() {
        let root = temp_supply();
        add(&root, "BAT0", "Battery", "55", "Charging");
        fs::write(root.join("BAT0/present"), "0").unwrap();
        assert_eq!(PowerStatus::read(&root), PowerStatus::NotPresent);
        fs::remove_dir_all(&root).unwrap();
        assert_eq!(PowerStatus::read(&root), PowerStatus::Unknown);
    }
    #[test]
    fn only_the_absent_battery_hides_the_tray_item() {
        assert!(PowerStatus::NotPresent.hides_item());
        assert!(!PowerStatus::Unknown.hides_item());
        assert!(!PowerStatus::Battery {
            percent: 5,
            charging: false
        }
        .hides_item());
    }

    #[test]
    fn peripheral_device_batteries_are_ignored() {
        let root = temp_supply();
        add(&root, "hidpp_battery_0", "Battery", "12", "Discharging");
        fs::write(root.join("hidpp_battery_0/scope"), "Device").unwrap();
        assert_eq!(PowerStatus::read(&root), PowerStatus::NotPresent);
        add(&root, "BAT0", "Battery", "80", "Discharging");
        fs::write(root.join("BAT0/scope"), "System").unwrap();
        assert_eq!(PowerStatus::read(&root).label(), "80%");
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn time_remaining_uses_the_kernel_rate_and_never_guesses() {
        use ChargeState::*;
        assert_eq!(
            minutes_remaining(Discharging, 30_000, 50_000, 15_000),
            Some(120)
        );
        assert_eq!(
            minutes_remaining(Charging, 30_000, 50_000, 10_000),
            Some(120)
        );
        assert_eq!(minutes_remaining(Discharging, 30_000, 50_000, 0), None);
        assert_eq!(minutes_remaining(Full, 50_000, 50_000, 10_000), None);
        assert_eq!(minutes_remaining(Discharging, 50_000_000, 50_000, 1), None);
    }

    #[test]
    fn detail_reads_state_and_time_and_is_absent_without_a_battery() {
        let root = temp_supply();
        assert_eq!(Detail::read(&root), None);
        add(&root, "AC", "Mains", "100", "Charging");
        assert_eq!(Detail::read(&root), None);
        add(&root, "BAT0", "Battery", "60", "Discharging");
        let bat = root.join("BAT0");
        fs::write(bat.join("energy_now"), "30000000").unwrap();
        fs::write(bat.join("energy_full"), "50000000").unwrap();
        fs::write(bat.join("power_now"), "15000000").unwrap();
        let detail = Detail::read(&root).unwrap();
        assert_eq!(detail.percent, 60);
        assert_eq!(detail.state, ChargeState::Discharging);
        assert_eq!(detail.minutes, Some(120));
        fs::write(bat.join("status"), "Full").unwrap();
        assert_eq!(Detail::read(&root).unwrap().state, ChargeState::Full);
        assert_eq!(Detail::read(&root).unwrap().minutes, None);
        fs::remove_dir_all(&root).unwrap();
    }
}
