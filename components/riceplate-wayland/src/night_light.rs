//! The built-in night light: warm screen colours through the compositor's
//! gamma control, for systems without wlsunset or gammastep.
//!
//! `riceplate-native --night-light KELVIN [HH:MM HH:MM]` is one small process
//! that `ricebowl de night-shift` starts and stops. It holds the gamma tables,
//! warm all the time or from the first time until the second, and sleeps until
//! the next change. When it ends, the compositor restores the normal colours.

use chrono::{Local, Timelike};
use std::ffi::CString;
use std::fs::File;
use std::io::{self, Write};
use std::os::fd::{AsFd, AsRawFd, FromRawFd, OwnedFd};
use wayland_client::{
    delegate_noop,
    globals::{registry_queue_init, GlobalListContents},
    protocol::{wl_output::WlOutput, wl_registry},
    Connection, Dispatch, Proxy, QueueHandle,
};
use wayland_protocols_wlr::gamma_control::v1::client::{
    zwlr_gamma_control_manager_v1::ZwlrGammaControlManagerV1,
    zwlr_gamma_control_v1::{self, ZwlrGammaControlV1},
};

const MIN_K: u32 = 2700;
const MAX_K: u32 = 6500;
/// The longest table a display is believed to have.
const MAX_RAMP: u32 = 1 << 16;
/// `daily_tools` looks for these words (gammastep says the same).
const UNSUPPORTED: &str = "Zero outputs support gamma adjustment";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Plan {
    kelvin: u32,
    /// Warm from the first minute of the day until the second.
    hours: Option<(u32, u32)>,
}

impl Plan {
    fn parse(args: &[String]) -> Option<Self> {
        let (kelvin, times) = args.split_first()?;
        let kelvin = kelvin
            .parse()
            .ok()
            .filter(|k| (MIN_K..=MAX_K).contains(k))?;
        let hours = match times {
            [] => None,
            [from, to] => Some((minute(from)?, minute(to)?)).filter(|(from, to)| from != to),
            _ => return None,
        };
        (times.is_empty() || hours.is_some()).then_some(Self { kelvin, hours })
    }

    fn warm_at(&self, minute: u32) -> bool {
        match self.hours {
            None => true,
            Some((from, to)) if from < to => (from..to).contains(&minute),
            Some((from, to)) => minute >= from || minute < to,
        }
    }

    /// Minutes from `minute` to the next change.
    fn until_change(&self, minute: u32) -> Option<u32> {
        let (from, to) = self.hours?;
        [from, to]
            .into_iter()
            .map(|at| (at + 1440 - minute - 1) % 1440 + 1)
            .min()
    }
}

fn minute(text: &str) -> Option<u32> {
    let (hour, minute) = text.split_once(':')?;
    if hour.len() != 2 || minute.len() != 2 {
        return None;
    }
    let (hour, minute): (u32, u32) = (hour.parse().ok()?, minute.parse().ok()?);
    (hour < 24 && minute < 60).then_some(hour * 60 + minute)
}

/// Share of red, green and blue in white light of `kelvin` (Tanner Helland's
/// fit of the black body curve), 1.0 each at 6500 K.
fn white_point(kelvin: u32) -> [f64; 3] {
    if kelvin >= MAX_K {
        return [1.0; 3];
    }
    let t = f64::from(kelvin) / 100.0;
    let green = (99.470_802_586_1 * t.ln() - 161.119_568_166_1) / 255.0;
    let blue = (138.517_731_223_1 * (t - 10.0).ln() - 305.044_792_730_7) / 255.0;
    [1.0, green.clamp(0.0, 1.0), blue.clamp(0.0, 1.0)]
}

/// The three tables one after the other, as the protocol wants them.
fn ramps(size: u32, kelvin: u32) -> Vec<u8> {
    let last = f64::from(size.max(2) - 1);
    white_point(kelvin)
        .into_iter()
        .flat_map(|share| {
            (0..size).map(move |i| (f64::from(i) / last * share * 65535.0).round() as u16)
        })
        .flat_map(u16::to_ne_bytes)
        .collect()
}

fn ramp_file(size: u32, kelvin: u32) -> io::Result<File> {
    let name = CString::new("riceplate-gamma").expect("static name");
    // SAFETY: `name` is a valid C string and the returned descriptor is owned
    // by nobody else.
    let mut file = unsafe {
        let fd = libc::memfd_create(name.as_ptr(), libc::MFD_CLOEXEC);
        if fd < 0 {
            return Err(io::Error::last_os_error());
        }
        File::from_raw_fd(fd)
    };
    file.write_all(&ramps(size, kelvin))?;
    // The compositor reads on from the shared file offset.
    io::Seek::rewind(&mut file)?;
    Ok(file)
}

struct Screen {
    /// Registry name, to notice an unplugged display.
    name: u32,
    output: WlOutput,
    control: ZwlrGammaControlV1,
    size: Option<u32>,
}

struct App {
    plan: Plan,
    manager: ZwlrGammaControlManagerV1,
    screens: Vec<Screen>,
    warm: bool,
}

impl App {
    fn add(&mut self, registry: &wl_registry::WlRegistry, name: u32, qh: &QueueHandle<Self>) {
        let output = registry.bind::<WlOutput, _, _>(name, 1, qh, ());
        let control = self.manager.get_gamma_control(&output, qh, ());
        self.screens.push(Screen {
            name,
            output,
            control,
            size: None,
        });
    }

    fn show(&self, screen: &Screen) {
        let Some(size) = screen.size else {
            return;
        };
        let kelvin = if self.warm { self.plan.kelvin } else { MAX_K };
        match ramp_file(size, kelvin) {
            Ok(file) => screen.control.set_gamma(file.as_fd()),
            Err(error) => eprintln!("Night light: {error}"),
        }
    }
}

impl Dispatch<ZwlrGammaControlV1, ()> for App {
    fn event(
        app: &mut Self,
        control: &ZwlrGammaControlV1,
        event: zwlr_gamma_control_v1::Event,
        (): &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        let Some(index) = app.screens.iter().position(|s| &s.control == control) else {
            return;
        };
        match event {
            zwlr_gamma_control_v1::Event::GammaSize { size } => {
                app.screens[index].size = Some(size).filter(|s| (2..=MAX_RAMP).contains(s));
                app.show(&app.screens[index]);
            }
            // No gamma table, or another program holds it.
            zwlr_gamma_control_v1::Event::Failed => {
                app.screens.remove(index).control.destroy();
            }
            _ => {}
        }
    }
}

impl Dispatch<wl_registry::WlRegistry, GlobalListContents> for App {
    fn event(
        app: &mut Self,
        registry: &wl_registry::WlRegistry,
        event: wl_registry::Event,
        _: &GlobalListContents,
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        match event {
            wl_registry::Event::Global {
                name, interface, ..
            } if interface == WlOutput::interface().name => app.add(registry, name, qh),
            wl_registry::Event::GlobalRemove { name } => {
                if let Some(index) = app.screens.iter().position(|s| s.name == name) {
                    app.screens.remove(index).control.destroy();
                }
            }
            _ => {}
        }
    }
}

delegate_noop!(App: ignore ZwlrGammaControlManagerV1);
delegate_noop!(App: ignore WlOutput);

/// Wakes at a wall clock time, also when the computer slept past it.
struct Alarm(OwnedFd);

impl Alarm {
    fn new() -> io::Result<Self> {
        // SAFETY: plain system call; the descriptor is owned by nobody else.
        unsafe {
            let fd =
                libc::timerfd_create(libc::CLOCK_REALTIME, libc::TFD_CLOEXEC | libc::TFD_NONBLOCK);
            if fd < 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(Self(OwnedFd::from_raw_fd(fd)))
        }
    }

    fn set(&self, unix_seconds: i64) -> io::Result<()> {
        // SAFETY: an all-zero itimerspec is valid, and it outlives the call.
        let done = unsafe {
            let mut spec: libc::itimerspec = std::mem::zeroed();
            spec.it_value.tv_sec = unix_seconds;
            // Setting the clock wakes the sleeper too.
            libc::timerfd_settime(
                self.0.as_raw_fd(),
                libc::TFD_TIMER_ABSTIME | libc::TFD_TIMER_CANCEL_ON_SET,
                &spec,
                std::ptr::null_mut(),
            )
        };
        (done == 0)
            .then_some(())
            .ok_or_else(io::Error::last_os_error)
    }

    fn drain(&self) {
        let mut count = [0_u8; 8];
        // SAFETY: the buffer is as long as said. The result does not matter:
        // the time is read anew after every wake-up.
        unsafe {
            libc::read(self.0.as_raw_fd(), count.as_mut_ptr().cast(), count.len());
        }
    }
}

pub fn run(args: &[String]) -> Result<(), String> {
    let plan = Plan::parse(args)
        .ok_or("Usage: riceplate-native --night-light KELVIN(2700-6500) [HH:MM HH:MM]")?;
    let conn = Connection::connect_to_env().map_err(|e| format!("Wayland connect failed: {e}"))?;
    let (globals, mut queue) =
        registry_queue_init::<App>(&conn).map_err(|e| format!("Wayland registry failed: {e}"))?;
    let qh = queue.handle();
    let manager = globals
        .bind::<ZwlrGammaControlManagerV1, _, _>(&qh, 1..=1, ())
        .map_err(|_| UNSUPPORTED)?;
    let alarm = Alarm::new().map_err(|e| format!("No timer: {e}"))?;
    let mut app = App {
        plan,
        manager,
        screens: Vec::new(),
        warm: false,
    };
    let mut first = true;
    loop {
        let now = Local::now();
        let minute = now.hour() * 60 + now.minute();
        let warm = plan.warm_at(minute);
        if let Some(minutes) = plan.until_change(minute) {
            let start = now.timestamp() - i64::from(now.second());
            alarm
                .set(start + i64::from(minutes) * 60)
                .map_err(|e| format!("No timer: {e}"))?;
        }
        if warm != app.warm {
            app.warm = warm;
            app.screens.iter().for_each(|screen| app.show(screen));
        }
        if first {
            first = false;
            for global in globals.contents().clone_list() {
                if global.interface == WlOutput::interface().name {
                    app.add(globals.registry(), global.name, &qh);
                }
            }
            queue
                .roundtrip(&mut app)
                .map_err(|e| format!("Wayland failed: {e}"))?;
            if app.screens.iter().all(|screen| screen.size.is_none()) {
                return Err(UNSUPPORTED.into());
            }
        }
        wait(&conn, &mut queue, &mut app, &alarm)?;
    }
}

/// Sleep until the compositor or the alarm has something.
fn wait(
    conn: &Connection,
    queue: &mut wayland_client::EventQueue<App>,
    app: &mut App,
    alarm: &Alarm,
) -> Result<(), String> {
    let failed = |e: &dyn std::fmt::Display| format!("Wayland failed: {e}");
    queue.dispatch_pending(app).map_err(|e| failed(&e))?;
    conn.flush().map_err(|e| failed(&e))?;
    let Some(guard) = queue.prepare_read() else {
        return Ok(());
    };
    let mut fds = [guard.connection_fd().as_raw_fd(), alarm.0.as_raw_fd()].map(|fd| libc::pollfd {
        fd,
        events: libc::POLLIN,
        revents: 0,
    });
    // SAFETY: both descriptors stay open during the call.
    let ready = unsafe { libc::poll(fds.as_mut_ptr(), fds.len() as libc::nfds_t, -1) };
    if ready < 0 {
        let error = io::Error::last_os_error();
        return match error.kind() {
            io::ErrorKind::Interrupted => Ok(()),
            _ => Err(failed(&error)),
        };
    }
    if fds[1].revents != 0 {
        alarm.drain();
    }
    if fds[0].revents != 0 {
        guard.read().map_err(|e| failed(&e))?;
        queue.dispatch_pending(app).map_err(|e| failed(&e))?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn plan(args: &[&str]) -> Option<Plan> {
        Plan::parse(&args.iter().map(|a| (*a).to_owned()).collect::<Vec<_>>())
    }

    #[test]
    fn only_a_sane_warmth_and_two_different_times_are_taken() {
        assert!(plan(&["4200"]).is_some_and(|p| p.hours.is_none()));
        assert_eq!(
            plan(&["3800", "21:00", "07:00"]).unwrap().hours,
            Some((1260, 420))
        );
        for bad in [
            &[][..],
            &["100"],
            &["9000"],
            &["warm"],
            &["4200", "21:00"],
            &["4200", "21:00", "21:00"],
            &["4200", "24:00", "07:00"],
            &["4200", "9:00", "07:00"],
        ] {
            assert_eq!(plan(bad), None, "{bad:?}");
        }
    }

    #[test]
    fn a_night_goes_past_midnight() {
        let night = plan(&["3800", "21:00", "07:00"]).unwrap();
        for (at, warm, next) in [
            (1259, false, 1),
            (1260, true, 600),
            (0, true, 420),
            (419, true, 1),
            (420, false, 840),
        ] {
            assert_eq!(night.warm_at(at), warm, "{at}");
            assert_eq!(night.until_change(at), Some(next), "{at}");
        }
        let day = plan(&["3800", "08:00", "10:00"]).unwrap();
        assert!(day.warm_at(500) && !day.warm_at(600) && !day.warm_at(0));
        assert_eq!(plan(&["3800"]).unwrap().until_change(5), None);
    }

    #[test]
    fn warm_light_keeps_red_and_loses_blue_first() {
        assert_eq!(white_point(6500), [1.0; 3]);
        let [red, green, blue] = white_point(3800);
        assert!(red > green && green > blue && blue > 0.3);
        let warmer = white_point(2700);
        assert!(warmer[1] < green && warmer[2] < blue);
    }

    #[test]
    fn a_ramp_file_holds_three_rising_tables() {
        let bytes = ramps(256, 6500);
        assert_eq!(bytes.len(), 256 * 3 * 2);
        let value = |i: usize| u16::from_ne_bytes([bytes[i * 2], bytes[i * 2 + 1]]);
        assert_eq!((value(0), value(255), value(256)), (0, 65535, 0));
        assert!((1..256).all(|i| value(i) > value(i - 1)));
    }
}
